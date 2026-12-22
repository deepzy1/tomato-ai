"""Competition automated evaluation hooks gated by ENABLE_EVAL_TEST_HOOKS."""

from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.security import generate_api_key, hash_api_key, mask_api_key
from app.db.models import ApiKey, Team


def require_eval_hooks_enabled(request: Request) -> None:
    """Return 404 Not Found unless ENABLE_EVAL_TEST_HOOKS is enabled."""
    if not request.app.state.settings.ENABLE_EVAL_TEST_HOOKS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Not Found",
        )


router = APIRouter(
    prefix="/api/eval",
    tags=["eval-hooks"],
    dependencies=[Depends(require_eval_hooks_enabled)],
)


class EvalTeamCreateRequest(BaseModel):
    """Request body for POST /api/eval/team (all fields optional)."""

    rpm: int = Field(default=60, ge=1)
    budget_inr: float = Field(default=500.0, ge=0.0)
    blocked_topics: list[str] = Field(default_factory=list)


class EvalTeamCreateResponse(BaseModel):
    """Response payload returning the newly created team's plaintext API key."""

    api_key: str


class EvalProvidersResponse(BaseModel):
    """Response payload listing chaos-testable provider names."""

    providers: list[str]


@router.post("/team", response_model=EvalTeamCreateResponse)
async def create_eval_team(
    request: Request,
    payload: EvalTeamCreateRequest | None = Body(default=None),
) -> EvalTeamCreateResponse:
    """Create an active evaluation team and return a fresh Bearer API key."""
    resolved = payload or EvalTeamCreateRequest()
    team_id = f"tm_{uuid4().hex[:12]}"
    key_id = f"key_{uuid4().hex[:12]}"
    raw_key = generate_api_key()

    team = Team(
        id=team_id,
        name=f"Eval Team {uuid4().hex[:8]}",
        description="Automated evaluation test team",
        owner="Eval Harness",
        routing_policy="CHEAPEST",
        rpm_limit=resolved.rpm,
        monthly_budget_inr=Decimal(str(resolved.budget_inr)),
        blocked_topics=list(resolved.blocked_topics),
        status="Active",
        is_demo_seed=False,
    )
    api_key = ApiKey(
        id=key_id,
        team_id=team_id,
        name="Eval Harness Key",
        key_hash=hash_api_key(raw_key),
        key_prefix=mask_api_key(raw_key),
        status="Active",
    )

    session_factory = request.app.state.db_session_factory
    async with session_factory() as session:
        session.add(team)
        await session.flush()
        session.add(api_key)
        await session.commit()

    return EvalTeamCreateResponse(api_key=raw_key)


@router.get("/providers", response_model=EvalProvidersResponse)
async def list_eval_providers(request: Request) -> EvalProvidersResponse:
    """Return the list of chaos-testable LLM providers."""
    registry = request.app.state.provider_registry
    return EvalProvidersResponse(providers=registry.provider_names)
