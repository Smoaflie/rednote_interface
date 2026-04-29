from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from interface_layer.api.responses import error_response
from interface_layer.api.routes import admin, comments, diagnostics, login, notes, search, sessions
from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore


def create_app() -> FastAPI:
    app = FastAPI(title="XHS Interface Layer API", version="0.1.0")
    app.state.session_store = SessionStore()
    app.add_exception_handler(InterfaceError, _interface_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.include_router(sessions.router)
    app.include_router(login.router)
    app.include_router(search.router)
    app.include_router(notes.router)
    app.include_router(comments.router)
    app.include_router(diagnostics.router)
    app.include_router(admin.router)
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
