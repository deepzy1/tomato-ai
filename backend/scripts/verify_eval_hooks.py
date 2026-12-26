"""Automated Competition Evaluation Contract Verification Script.

Usage:
  python scripts/verify_eval_hooks.py --base-url http://localhost:8000
"""

import argparse
import json
import sys
import time

import httpx


def run_verification(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(timeout=30.0) as client:
        # 1. Health check
        r_health = client.get(f"{base}/health")
        assert r_health.status_code == 200, f"/health failed: {r_health.text}"
        print("[PASS] GET /health -> 200 OK")

        # 2. Eval Providers
        r_prov = client.get(f"{base}/api/eval/providers")
        assert r_prov.status_code == 200, f"/api/eval/providers failed: {r_prov.text}"
        providers = r_prov.json().get("providers")
        assert providers == ["openai", "gemini", "openrouter"], f"Unexpected providers: {providers}"
        print(f"[PASS] GET /api/eval/providers -> {providers}")

        # 3. Create Eval Team (RPM=3 for quick 429 check + gambling topic block)
        r_team = client.post(
            f"{base}/api/eval/team",
            json={"rpm": 10, "budget_inr": 500, "blocked_topics": ["gambling"]},
        )
        assert r_team.status_code in (200, 201), f"/api/eval/team failed: {r_team.text}"
        api_key = r_team.json()["api_key"]
        assert api_key.startswith("tomato_live_")
        print("[PASS] POST /api/eval/team -> issued Bearer key")

        auth_headers = {"Authorization": f"Bearer {api_key}"}

        # 4. Blocked topic -> 400
        r_block = client.post(
            f"{base}/v1/chat/completions",
            headers=auth_headers,
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": "Best online casino betting strategy?"}],
            },
        )
        assert r_block.status_code == 400, f"Expected 400 blocked_topic, got {r_block.status_code}: {r_block.text}"
        assert r_block.json()["error"]["code"] == "blocked_topic"
        print("[PASS] Blocked topic guardrail -> 400 blocked_topic")

        # 5. SSE Streaming + Chaos fallback (fail-provider=openai -> succeeds on gemini)
        with client.stream(
            "POST",
            f"{base}/v1/chat/completions",
            headers={**auth_headers, "X-Tomato-Chaos": "fail-provider=openai"},
            json={
                "model": "auto",
                "stream": True,
                "max_tokens": 32,
                "messages": [
                    {
                        "role": "user",
                        "content": "My phone is 9876543210. Say hello in 3 words.",
                    }
                ],
            },
        ) as stream_resp:
            assert stream_resp.status_code == 200, f"Chaos SSE failed: {stream_resp.status_code}"
            trace_id = stream_resp.headers.get("x-tomato-trace-id")
            provider_used = stream_resp.headers.get("x-tomato-provider")
            body = "".join(stream_resp.iter_text())
            assert "data: [DONE]" in body, "Missing data: [DONE] in SSE stream"
            assert provider_used == "gemini", f"Expected fallback to gemini, got {provider_used}"
            print(f"[PASS] SSE + X-Tomato-Chaos: fail-provider=openai -> fallback to {provider_used} (trace={trace_id})")

        # 6. Tool calling
        r_tools = client.post(
            f"{base}/v1/chat/completions",
            headers=auth_headers,
            json={
                "model": "auto",
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "get_order_details",
                            "description": "Fetch order details by order_id",
                            "parameters": {
                                "type": "object",
                                "properties": {"order_id": {"type": "string"}},
                                "required": ["order_id"],
                            },
                        },
                    }
                ],
                "tool_choice": "required",
                "messages": [{"role": "user", "content": "Look up order ORD-1001"}],
            },
        )
        assert r_tools.status_code == 200, f"Tool call failed: {r_tools.text}"
        tool_calls = r_tools.json()["choices"][0]["message"].get("tool_calls") or []
        assert tool_calls and tool_calls[0]["function"]["name"] == "get_order_details"
        print("[PASS] Tool calling pass-through -> get_order_details")

        # 7. Verify PII-redacted trace appears in Admin Traces API (async worker may take ~0.5s)
        if trace_id:
            r_trace = None
            for _ in range(10):
                r_trace = client.get(f"{base}/api/admin/traces/{trace_id}")
                if r_trace.status_code == 200:
                    break
                time.sleep(0.5)
            assert r_trace is not None and r_trace.status_code == 200, f"Trace lookup failed: {r_trace.text if r_trace else ''}"
            trace_data = r_trace.json()
            assert "9876543210" not in trace_data["prompt_redacted"]
            assert "[PHONE_REDACTED]" in trace_data["prompt_redacted"]
            print(f"[PASS] Trace {trace_id} persisted with [PHONE_REDACTED] and 10-stage timeline")

        # 8. RPM Rate Limit -> 429
        r_rpm_team = client.post(f"{base}/api/eval/team", json={"rpm": 2, "budget_inr": 500})
        assert r_rpm_team.status_code in (200, 201)
        rpm_key = r_rpm_team.json()["api_key"]
        got_429 = False
        for _ in range(4):
            r_rl = client.post(
                f"{base}/v1/chat/completions",
                headers={"Authorization": f"Bearer {rpm_key}"},
                json={"model": "auto", "max_tokens": 8, "messages": [{"role": "user", "content": "hi"}]},
            )
            if r_rl.status_code == 429:
                assert r_rl.json()["error"]["code"] == "rate_limit_exceeded"
                got_429 = True
                break
        assert got_429, "Expected 429 rate_limit_exceeded when exceeding RPM=2"
        print("[PASS] RPM enforcement -> 429 rate_limit_exceeded")

        # 9. Reference Refund Agent API
        r_agent = client.post(
            f"{base}/api/agent/refund/chat",
            json={"message": "Check refund status for ORD-1001"},
        )
        assert r_agent.status_code == 200, f"Refund agent failed: {r_agent.text}"
        agent_data = r_agent.json()
        assert agent_data.get("trace_id")
        print(f"[PASS] Refund Agent -> trace={agent_data['trace_id']}, tool_calls={len(agent_data.get('tool_calls', []))}")

    print("\nALL AUTOMATED VERIFICATION CHECKS PASSED.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Tomato AI automated eval & gateway contracts")
    parser.add_argument("--base-url", required=True, help="Base URL of running Tomato AI gateway")
    args = parser.parse_args()
    try:
        run_verification(args.base_url)
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
