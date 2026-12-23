"""Gateway Data Plane HTTP endpoints (POST /v1/chat/completions)."""

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from app.gateway.schemas import ChatCompletionRequest, ChatCompletionResponse
from app.gateway.service import GatewayService, GatewayStreamResult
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
    x_tomato_chaos: str | None = Header(default=None, alias="X-Tomato-Chaos"),
    x_tomato_cache: str | None = Header(default=None, alias="X-Tomato-Cache"),
    cache_control: str | None = Header(default=None, alias="Cache-Control"),
    provider_registry: ProviderRegistry = Depends(get_provider_registry),
) -> Response:
    """OpenAI-compatible chat completions endpoint (non-streaming and SSE streaming)."""
    service = GatewayService(
        settings=request.app.state.settings,
        redis_client=request.app.state.redis,
        session_factory=request.app.state.db_session_factory,
        provider_registry=provider_registry,
        semantic_cache=getattr(request.app.state, "semantic_cache", None),
        http_client=getattr(request.app.state, "http_client", None),
    )
    result = await service.handle_chat_completion(
        authorization=authorization,
        payload=payload,
        chaos_header=x_tomato_chaos,
        cache_header=x_tomato_cache or cache_control,
    )
    if isinstance(result, GatewayStreamResult):
        return StreamingResponse(
            result.stream,
            status_code=200,
            media_type="text/event-stream",
            headers=result.headers,
        )
    return JSONResponse(
        status_code=200,
        content=result.response.model_dump(),
        headers=result.headers,
    )
