from __future__ import annotations

import secrets
from typing import Any

from interface_layer.services.errors import InterfaceError


def success(operation: str, data: dict[str, Any] | None = None, *, session_id: str | None = None) -> dict[str, Any]:
    return {"ok": True, "data": data or {}, "meta": _meta(operation, session_id)}


def failure(operation: str, error: InterfaceError, *, session_id: str | None = None) -> dict[str, Any]:
    spec = error.spec
    return {
        "ok": False,
        "error": {
            "code": error.code,
            "message": error.message or spec.message,
            "retryable": spec.retryable,
            "action": spec.action,
            "details": error.details,
        },
        "meta": _meta(operation, session_id),
    }


def _meta(operation: str, session_id: str | None) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "request_id": f"req_{secrets.token_hex(8)}",
        "operation": operation,
        "retry_count": 0,
        "warnings": [],
    }
    if session_id is not None:
        meta["session_id"] = session_id
    return meta
