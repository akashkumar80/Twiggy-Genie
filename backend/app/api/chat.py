import json
import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import convert_messages, create_genie_agent
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import User
from app.services import commerce

router = APIRouter(prefix="/api", tags=["chat"])


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    stream: bool = True


@router.post("/chat")
async def chat_endpoint(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        agent = await create_genie_agent(current_user)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    lc_messages = convert_messages([m.model_dump() for m in payload.messages])

    if not payload.stream:
        t0 = time.perf_counter()
        result = await agent.ainvoke({"messages": lc_messages})
        latency_ms = round((time.perf_counter() - t0) * 1000)

        tool_calls: list[dict] = []
        final_reply = ""
        for msg in result.get("messages", []):
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls.append({"name": tc.get("name"), "args": tc.get("args")})
            if getattr(msg, "type", None) == "ai" and isinstance(msg.content, str) and msg.content.strip():
                final_reply = msg.content

        cart = await commerce.view_cart(db=db, user=current_user)
        return {
            "reply": final_reply,
            "tool_calls": tool_calls,
            "cart": cart.model_dump(mode="json"),
            "latency_ms": latency_ms,
        }

    async def event_stream():
        t0 = time.perf_counter()
        tool_calls_count = 0
        try:
            async for event in agent.astream_events({"messages": lc_messages}, version="v2"):
                kind = event.get("event")
                if kind == "on_tool_start":
                    tool_calls_count += 1
                    data = {
                        "name": event.get("name"),
                        "input": event.get("data", {}).get("input"),
                    }
                    yield f"event: tool_call\ndata: {json.dumps(data, default=str)}\n\n"
                elif kind == "on_tool_end":
                    raw_out = event.get("data", {}).get("output")
                    content = getattr(raw_out, "content", raw_out)
                    data = {
                        "name": event.get("name"),
                        "output": str(content)[:800],
                    }
                    yield f"event: tool_result\ndata: {json.dumps(data, default=str)}\n\n"
                elif kind == "on_chat_model_stream":
                    chunk = event.get("data", {}).get("chunk")
                    text = getattr(chunk, "content", "")
                    if isinstance(text, str) and text:
                        yield f"event: token\ndata: {json.dumps({'text': text})}\n\n"

            cart = await commerce.view_cart(db=db, user=current_user)
            yield f"event: cart\ndata: {json.dumps(cart.model_dump(mode='json'))}\n\n"
            yield f"event: done\ndata: {json.dumps({'latency_ms': round((time.perf_counter() - t0) * 1000), 'tool_calls': tool_calls_count})}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
