"""Reference Refund Resolution Agent HTTP endpoints (/api/agent/refund/*)."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.agent.mock_orders import list_mock_orders
from app.agent.refund_agent import RefundAgentService

router = APIRouter(prefix="/api/agent/refund", tags=["refund-agent"])


class RefundChatRequest(BaseModel):
    """Request body for POST /api/agent/refund/chat."""

    message: str = Field(min_length=1, max_length=2000)
    history: list[dict[str, Any]] = Field(default_factory=list)
    model: str = "auto"
    chaos_header: str | None = None


@router.post("/chat")
async def refund_agent_chat(
    request: Request, body: RefundChatRequest
) -> dict[str, Any]:
    """Execute the Refund Resolution Agent through POST /v1/chat/completions."""
    agent = RefundAgentService(request.app)
    try:
        return await agent.chat(
            message=body.message,
            history=body.history,
            model=body.model,
            chaos_header=body.chaos_header,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/orders")
async def refund_agent_orders(request: Request) -> dict[str, Any]:
    """Return current mock orders (ORD-1001, ORD-1002, ORD-1003)."""
    async with request.app.state.db_session_factory() as session:
        orders = await list_mock_orders(session)
    return {"items": orders}
