from __future__ import annotations

from fastapi import Header, Request

from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore


def get_store(request: Request) -> SessionStore:
    return request.app.state.session_store


def require_admin(x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")) -> None:
    if x_admin_token != "dev-admin-token":
        raise InterfaceError("admin_unauthorized")
