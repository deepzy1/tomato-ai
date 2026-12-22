"""OpenAI-compatible error payloads and FastAPI exception handlers."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class GatewayError(Exception):
    """Structured error raised by gateway/API handlers to emit OpenAI-compatible JSON."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        error_type: str = "invalid_request_error",
        code: str = "bad_request",
        param: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_type = error_type
        self.code = code
        self.param = param
        self.headers = headers or {}


def openai_error_payload(
    message: str,
    error_type: str = "invalid_request_error",
    code: str = "bad_request",
    param: str | None = None,
) -> dict[str, Any]:
    """Build an OpenAI-compatible error dictionary."""
    return {
        "error": {
            "message": message,
            "type": error_type,
            "param": param,
            "code": code,
        }
    }


def openai_error_response(
    status_code: int,
    message: str,
    error_type: str = "invalid_request_error",
    code: str = "bad_request",
    param: str | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Create a JSONResponse formatted according to OpenAI error conventions."""
    return JSONResponse(
        status_code=status_code,
        content=openai_error_payload(
            message=message,
            error_type=error_type,
            code=code,
            param=param,
        ),
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application."""

    @app.exception_handler(GatewayError)
    async def handle_gateway_error(_request: Request, exc: GatewayError) -> JSONResponse:
        return openai_error_response(
            status_code=exc.status_code,
            message=exc.message,
            error_type=exc.error_type,
            code=exc.code,
            param=exc.param,
            headers=exc.headers,
        )
