from __future__ import annotations

import secrets
from contextvars import ContextVar, Token
from typing import Any

from fastapi.responses import JSONResponse

from interface_layer.models.common import ApiError, ErrorEnvelope, ResponseMeta, SuccessEnvelope
from interface_layer.services.errors import InterfaceError

DEBUG_RAW_HEADER = "X-Debug-Raw"
_DEBUG_RAW_MODE: ContextVar[bool] = ContextVar("debug_raw_mode", default=False)


def ok(operation: str, data: dict[str, Any] | None = None, session_id: str | None = None, status_code: int = 200) -> JSONResponse:
    meta = ResponseMeta(request_id=_request_id(), operation=operation, session_id=session_id)
    body = SuccessEnvelope(data=data or {}, meta=meta)
    return JSONResponse(status_code=status_code, content=_response_content(body.model_dump(exclude_none=True)))


def error_response(error: InterfaceError, operation: str, session_id: str | None = None) -> JSONResponse:
    spec = error.spec
    api_error = ApiError(
        code=error.code,
        message=error.message or spec.message,
        retryable=spec.retryable,
        action=spec.action,
        details=error.details,
    )
    meta = ResponseMeta(request_id=_request_id(), operation=operation, session_id=session_id)
    body = ErrorEnvelope(error=api_error, meta=meta)
    return JSONResponse(status_code=spec.status_code, content=_response_content(body.model_dump(exclude_none=True)))


def set_debug_raw_mode(enabled: bool) -> Token[bool]:
    return _DEBUG_RAW_MODE.set(enabled)


def reset_debug_raw_mode(token: Token[bool]) -> None:
    _DEBUG_RAW_MODE.reset(token)


def _request_id() -> str:
    return f"req_{secrets.token_hex(8)}"


def _response_content(content: dict[str, Any]) -> dict[str, Any]:
    if _DEBUG_RAW_MODE.get():
        return content
    return _strip_raw(content)


def _strip_raw(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _strip_raw(item) for key, item in value.items() if key != "raw"}
    if isinstance(value, list):
        return [_strip_raw(item) for item in value]
    return value
