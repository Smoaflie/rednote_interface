from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from interface_layer.api.responses import error_response
from interface_layer.api.routes import admin, comments, diagnostics, login, notes, search, sessions
from interface_layer.mcp import create_mcp_server
from interface_layer.runtime.base import RuntimeBackend
from interface_layer.runtime.factory import build_runtime
from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore


def create_app(runtime: RuntimeBackend | None = None, profile_root: Path | None = None) -> FastAPI:
    profiles = profile_root or Path(os.getenv("XHS_INTERFACE_PROFILE_ROOT", "browser_data/sessions"))
    store = SessionStore(runtime or build_runtime(), profile_root=profiles)
    mcp_server = create_mcp_server(store)
    mcp_app = mcp_server.streamable_http_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(title="XHS Interface Layer API", version="0.1.0", lifespan=lifespan)
    app.state.session_store = store
    app.state.mcp_server = mcp_server
    app.add_exception_handler(InterfaceError, _interface_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.include_router(sessions.router)
    app.include_router(login.router)
    app.include_router(search.router)
    app.include_router(notes.router)
    app.include_router(comments.router)
    app.include_router(diagnostics.router)
    app.include_router(admin.router)
    app.mount("/mcp", mcp_app)
    return app


async def _interface_error_handler(request: Request, exc: InterfaceError):
    return error_response(exc, _operation_id(request), request.path_params.get("session_id"))


async def _validation_error_handler(request: Request, exc: RequestValidationError):
    code = "login_required_input" if await _is_login_input_error(request) else "invalid_request"
    return error_response(InterfaceError(code, details={"errors": exc.errors()}), _operation_id(request), request.path_params.get("session_id"))


def _operation_id(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "operation_id", None) or getattr(route, "name", "unknown")


async def _is_login_input_error(request: Request) -> bool:
    if not request.url.path.endswith("/login"):
        return False
    try:
        body = await request.json()
    except Exception:
        return False
    return body.get("action") in {"cookie", "phone_start", "phone_submit"}
