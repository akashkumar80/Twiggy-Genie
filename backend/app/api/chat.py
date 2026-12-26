import json
import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import convert_messages, create_genie_agent, get_llm_candidates
from app.core.database import get_session_factory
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


def _extract_text(obj) -> str:
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    # LangChain 1.x BaseMessage / AIMessageChunk .text property
    text_attr = getattr(obj, "text", None)
    if isinstance(text_attr, str) and text_attr:
        return text_attr
    content = getattr(obj, "content", obj)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block and block.get("type") != "thinking":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    return ""


@router.post("/chat")
async def chat_endpoint(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
):
    try:
        candidates = get_llm_candidates()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    lc_messages = convert_messages([m.model_dump() for m in payload.messages])

    if not payload.stream:
        t0 = time.perf_counter()
        last_err: Exception | None = None
        result = None
        for llm in candidates:
            try:
                agent = await create_genie_agent(current_user, llm_override=llm)
                result = await agent.ainvoke({"messages": lc_messages})
                break
            except Exception as exc:
                last_err = exc
        if result is None:
            raise HTTPException(status_code=503, detail=str(last_err)) from last_err
        latency_ms = round((time.perf_counter() - t0) * 1000)

        tool_calls: list[dict] = []
        final_reply = ""
        for msg in result.get("messages", []):
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls.append({"name": tc.get("name"), "args": tc.get("args")})
            if getattr(msg, "type", None) == "ai":
                extracted = _extract_text(msg.content).strip()
                if extracted:
                    final_reply = extracted

        async with get_session_factory()() as fresh_db:
            cart = await commerce.view_cart(db=fresh_db, user=current_user)
        return {
            "reply": final_reply,
            "tool_calls": tool_calls,
            "cart": cart.model_dump(mode="json"),
            "latency_ms": latency_ms,
        }

    async def event_stream():
        t0 = time.perf_counter()
        tool_calls_count = 0
        streamed_text = False
        last_ai_text = ""
        last_err: Exception | None = None

        for llm in candidates:
            try:
                agent = await create_genie_agent(current_user, llm_override=llm)
                async for update in agent.astream({"messages": lc_messages}, stream_mode="updates"):
                    for _node_name, node_data in update.items():
                        if not isinstance(node_data, dict):
                            continue
                        for msg in node_data.get("messages", []):
                            msg_type = getattr(msg, "type", None)
                            if msg_type == "ai":
                                for tc in getattr(msg, "tool_calls", None) or []:
                                    tool_calls_count += 1
                                    data = {
                                        "name": tc.get("name"),
                                        "input": tc.get("args"),
                                    }
                                    yield f"event: tool_call\ndata: {json.dumps(data, default=str)}\n\n"
                                text = _extract_text(msg)
                                if text:
                                    streamed_text = True
                                    last_ai_text = text
                                    yield f"event: token\ndata: {json.dumps({'text': text})}\n\n"
                            elif msg_type == "tool":
                                data = {
                                    "name": getattr(msg, "name", "tool"),
                                    "output": _extract_text(msg)[:800],
                                }
                                yield f"event: tool_result\ndata: {json.dumps(data, default=str)}\n\n"
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                if streamed_text:
                    break

        if last_err is not None and not streamed_text:
            yield f"event: error\ndata: {json.dumps({'detail': str(last_err)})}\n\n"
            return

        if not streamed_text and last_ai_text:
            yield f"event: token\ndata: {json.dumps({'text': last_ai_text})}\n\n"

        async with get_session_factory()() as fresh_db:
            cart = await commerce.view_cart(db=fresh_db, user=current_user)
        yield f"event: cart\ndata: {json.dumps(cart.model_dump(mode='json'))}\n\n"
        yield f"event: done\ndata: {json.dumps({'latency_ms': round((time.perf_counter() - t0) * 1000), 'tool_calls': tool_calls_count})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
