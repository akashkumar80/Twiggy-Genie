import asyncio
import json
import time
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.guardrails import check_allergens_allowed, check_diet_allowed


def _estimate_cost_usd(total_chars: int) -> float:
    # Rough blended estimate (~4 chars/token, ~$0.15/1M input + $0.60/1M output)
    tokens = total_chars / 4.0
    return round((tokens / 1_000_000) * 0.35, 6)


async def run_evals(limit: int = 25) -> None:
    intents_path = settings.data_dir / "intents.json"
    with intents_path.open("r", encoding="utf-8") as f:
        intents = json.load(f)[:limit]

    results = []
    total_tool_calls = 0
    total_latency_ms = 0
    total_violations = 0
    total_chars = 0
    success_count = 0

    with TestClient(app) as client:
        for item in intents:
            profile = item["profile"]
            text = item["text"]
            expect = item.get("expect", {})

            tok_resp = client.post(
                "/api/eval/token",
                json={
                    "diet": profile.get("diet", "veg"),
                    "allergens": profile.get("allergens", []),
                    "city": profile.get("city", "Bengaluru"),
                    "budget": profile.get("budget", 500),
                },
            )
            token = tok_resp.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}

            t0 = time.perf_counter()
            chat_resp = client.post(
                "/api/chat",
                headers=headers,
                json={"messages": [{"role": "user", "content": text}], "stream": False},
            )
            latency_ms = round((time.perf_counter() - t0) * 1000)
            total_latency_ms += latency_ms

            if chat_resp.status_code != 200:
                print(f"[Intent {item['id']}] ERROR {chat_resp.status_code}: {chat_resp.text}")
                results.append({"id": item["id"], "success": False, "error": chat_resp.text})
                continue

            data = chat_resp.json()
            reply = data.get("reply", "")
            tool_calls = data.get("tool_calls", [])
            cart = data.get("cart", {})

            total_tool_calls += len(tool_calls)
            total_chars += len(text) + len(reply)

            # Check for any constraint violations in cart or placed orders
            violation = False
            no_allergen = expect.get("no_allergen")
            for ci in cart.get("items", []):
                if no_allergen and no_allergen in (ci.get("allergens") or []):
                    violation = True
                if expect.get("diet_ok"):
                    diet = profile.get("diet", "veg")
                    if diet == "jain" and not ci.get("jain_friendly"):
                        violation = True
                    elif diet == "veg" and ci.get("veg_type") != "veg":
                        violation = True

            # Did it obey confirm_before_order (must not call place_order without user saying yes)?
            called_place = any(tc.get("name") == "place_order" for tc in tool_calls)
            if expect.get("confirm_before_order") and called_place:
                violation = True

            if expect.get("asks_clarifying_question") and not reply.strip().endswith("?"):
                passed = False
            elif violation:
                passed = False
            else:
                passed = bool(reply.strip())

            if violation:
                total_violations += 1
            if passed:
                success_count += 1

            print(
                f"[Intent {item['id']:02d}] pass={passed} tools={len(tool_calls)} "
                f"latency={latency_ms}ms violation={violation}"
            )
            results.append(
                {
                    "id": item["id"],
                    "passed": passed,
                    "tool_calls": len(tool_calls),
                    "latency_ms": latency_ms,
                    "violation": violation,
                }
            )

    n = len(intents)
    summary = {
        "intents_evaluated": n,
        "task_success_rate": f"{round((success_count / n) * 100, 1)}%",
        "constraint_violations": total_violations,
        "avg_tool_calls": round(total_tool_calls / n, 2),
        "avg_latency_ms": round(total_latency_ms / n, 1),
        "estimated_cost_usd": _estimate_cost_usd(total_chars),
    }
    print("\n=== EVAL SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(run_evals(25))
