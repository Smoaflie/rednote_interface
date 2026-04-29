from __future__ import annotations

from fastapi import APIRouter, Depends

from interface_layer.api.dependencies import get_store
from interface_layer.api.responses import ok
from interface_layer.models.requests import BindSessionRequest, CreateSessionRequest, TokenRequest
from interface_layer.services.session_store import SessionStore

router = APIRouter(prefix="/v1/sessions", tags=["Sessions"])


@router.get("", operation_id="listSessions")
def list_sessions(bound: bool | None = None, status: str | None = None, store: SessionStore = Depends(get_store)):
    return ok("listSessions", {"items": store.list_sessions(bound=bound, status=status)})


@router.post("", operation_id="createSession")
def create_session(request: CreateSessionRequest | None = None, store: SessionStore = Depends(get_store)):
    purpose = request.purpose if request else None
    options = request.model_dump(exclude={"purpose"}, exclude_none=True) if request else {}
    return ok("createSession", store.create_session(purpose, options), status_code=201)


@router.post("/{session_id}/bind", operation_id="bindSession")
async def bind_session(session_id: str, request: BindSessionRequest | None = None, store: SessionStore = Depends(get_store)):
    options = request.model_dump(exclude_none=True) if request else {}
    return ok("bindSession", await store.bind(session_id, options), session_id=session_id)


@router.post("/{session_id}/unbind", operation_id="unbindSession")
def unbind_session(session_id: str, request: TokenRequest, store: SessionStore = Depends(get_store)):
    store.unbind(session_id, request.token)
    return ok("unbindSession", {}, session_id=session_id)
