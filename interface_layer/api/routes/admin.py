from __future__ import annotations

from fastapi import APIRouter, Depends

from interface_layer.api.dependencies import get_store, require_admin
from interface_layer.api.responses import ok
from interface_layer.services.session_store import SessionStore

router = APIRouter(prefix="/admin/v1/sessions", tags=["Admin"], dependencies=[Depends(require_admin)])


@router.post("/{session_id}/force-unbind", operation_id="adminForceUnbindSession")
def force_unbind(session_id: str, store: SessionStore = Depends(get_store)):
    store.force_unbind(session_id)
    return ok("adminForceUnbindSession", {}, session_id=session_id)


@router.delete("/{session_id}", operation_id="adminDestroySession")
async def destroy_session(session_id: str, store: SessionStore = Depends(get_store)):
    await store.destroy(session_id)
    return ok("adminDestroySession", {}, session_id=session_id)
