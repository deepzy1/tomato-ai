"""Gateway Data Plane HTTP endpoints (POST /v1/chat/completions)."""

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.gateway.schemas import ChatCompletionRequest, ChatCompletionResponse
from app.gateway.service import GatewayService
from app.providers.registry import ProviderRegistry

router = APIRouter(tags=["gateway"])


def get_provider_registry(request: Request) -> ProviderRegistry:
    """Resolve the active ProviderRegistry from application state."""
    return request.app.state.provider_registry


@router.post(
    "/v1/chat/completions",
    response_model=ChatCompletionResponse,
)
async def create_chat_completion(
    request: Request,
    payload: ChatCompletionRequest,
    authorization: str | None = Header(default=None),
    provider_registry: ProviderRegistry = Depends(get_provider_registry),
) -> JSONResponse:
    """OpenAI-compatible chat completions endpoint."""
    service = GatewayService(
        settings=request.app.state.settings,
        redis_client=request.app.state.redis,
        session_factory=request.app.state.db_session_factory,
        provider_registry=provider_registry,
    )
    result = await service.handle_chat_completion(
        authorization=authorization,
        payload=payload,
    )
    return JSONResponse(
        status_code=200,
        content=result.response.model_dump(),
        headers=result.headers,
    )
