from __future__ import annotations

import secrets
from typing import Any

from fastapi.responses import JSONResponse

from interface_layer.models.common import ApiError, ErrorEnvelope, ResponseMeta, SuccessEnvelope
from interface_layer.services.errors import InterfaceError


def ok(operation: str, data: dict[str, Any] | None = None, session_id: str | None = None, status_code: int = 200) -> JSONResponse:
    meta = ResponseMeta(request_id=_request_id(), operation=operation, session_id=session_id)
    body = SuccessEnvelope(data=data or {}, meta=meta)
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True))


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
    return JSONResponse(status_code=spec.status_code, content=body.model_dump(exclude_none=True))


def _request_id() -> str:
    return f"req_{secrets.token_hex(8)}"
