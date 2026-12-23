"""OpenAI-compatible tool schemas and local executor for the Refund Resolution Agent."""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.mock_orders import (
    check_refund_status,
    get_order_details,
    initiate_refund_request,
)

REFUND_AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": (
                "Fetch complete order details including item, amount in INR, delivery date, "
                "order status, refund status, and refund eligibility by order_id (e.g. ORD-1001)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID to look up, such as ORD-1001, ORD-1002, or ORD-1003.",
                    }
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_refund_status",
            "description": (
                "Check the current refund status, eligibility, and expected payout ETA for an order."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID to check, such as ORD-1001.",
                    }
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "initiate_refund_request",
            "description": (
                "Initiate a simulated refund request in the mock orders database when the customer "
                "asks to start/process a refund and the order is eligible."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The eligible order ID, such as ORD-1002.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Short reason provided by the customer for the refund request.",
                    },
                },
                "required": ["order_id"],
            },
        },
    },
]


def _parse_arguments(raw_arguments: Any) -> dict[str, Any]:
    if isinstance(raw_arguments, dict):
        return raw_arguments
    if isinstance(raw_arguments, str) and raw_arguments.strip():
        try:
            parsed = json.loads(raw_arguments)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
    return {}


async def execute_refund_tool(
    session: AsyncSession,
    *,
    tool_name: str,
    raw_arguments: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute a refund tool locally against Postgres mock_orders and return (parsed_args, result)."""
    args = _parse_arguments(raw_arguments)
    order_id = str(args.get("order_id") or "").strip()

    if tool_name == "get_order_details":
        result = await get_order_details(session, order_id)
    elif tool_name == "check_refund_status":
        result = await check_refund_status(session, order_id)
    elif tool_name == "initiate_refund_request":
        reason = str(args.get("reason") or "Customer requested refund").strip()
        result = await initiate_refund_request(session, order_id, reason=reason)
    else:
        result = {"error": f"Unknown tool '{tool_name}'"}

    return args, result
