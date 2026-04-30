from __future__ import annotations

from typing import Any, Callable, Coroutine

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from interface_layer.models.requests import (
    BindSessionRequest,
    BackendMode,
    CookieLoginActionRequest,
    CreateSessionRequest,
    FetchRootCommentsRequest,
    FetchSubCommentsRequest,
    OpenNoteByXsecRequest,
    OpenNoteFromSearchRequest,
    PhoneStartLoginActionRequest,
    PhoneSubmitLoginActionRequest,
    QrcodeLoginActionRequest,
    SearchPostsRequest,
    SearchSort,
    TokenRequest,
    XsecSource,
)
from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore

from .schemas import failure, success

ADMIN_TOKEN = "dev-admin-token"


def register_tools(mcp: FastMCP, store: SessionStore) -> None:
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
    destructive = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)

    @mcp.tool(annotations=read)
    def xhs_session_list(bound: bool | None = None, status: str | None = None) -> dict[str, Any]:
        return _wrap("xhs_session_list", lambda: success("xhs_session_list", {"items": store.list_sessions(bound, status)}))

    @mcp.tool(annotations=write)
    def xhs_session_create(purpose: str | None = None) -> dict[str, Any]:
        return _wrap(
            "xhs_session_create",
            lambda: success("xhs_session_create", store.create_session(purpose, CreateSessionRequest(purpose=purpose).model_dump(exclude={"purpose"}, exclude_none=True))),
        )

    @mcp.tool(annotations=write)
    async def xhs_session_bind(session_id: str, backend_mode: BackendMode | None = None) -> dict[str, Any]:
        request = BindSessionRequest(backend_mode=backend_mode)
        return await _awrap("xhs_session_bind", session_id, lambda: store.bind(session_id, request.model_dump(exclude_none=True)))

    @mcp.tool(annotations=write)
    def xhs_session_unbind(session_id: str, token: str) -> dict[str, Any]:
        request = TokenRequest(token=token)
        return _wrap("xhs_session_unbind", lambda: _unbind(store, session_id, request.token), session_id=session_id)

    @mcp.tool(annotations=write)
    async def xhs_login_run_action(
        session_id: str,
        token: str,
        action: str,
        cookie: str | None = None,
        phone: str | None = None,
        code: str | None = None,
    ) -> dict[str, Any]:
        request = _login_request(token, action, cookie, phone, code)
        return await _awrap("xhs_login_run_action", session_id, lambda: store.run_login_action(session_id, request))

    @mcp.tool(annotations=read)
    async def xhs_login_get_status(session_id: str, token: str | None = None) -> dict[str, Any]:
        return await _awrap("xhs_login_get_status", session_id, lambda: store.get_login_status(session_id, token))

    @mcp.tool(annotations=write)
    async def xhs_search_posts(
        session_id: str,
        token: str,
        keyword: str,
        sort: SearchSort = "general",
        page: int = 1,
        page_size: int = 20,
        limit: int = 20,
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        request = SearchPostsRequest(token=token, keyword=keyword, sort=sort, page=page, page_size=page_size, limit=limit, filters=filters or {})
        return await _awrap("xhs_search_posts", session_id, lambda: store.search_posts(session_id, token, request))

    @mcp.tool(annotations=write)
    async def xhs_note_open_from_search(session_id: str, token: str, search_ref_id: str) -> dict[str, Any]:
        request = OpenNoteFromSearchRequest(token=token, search_ref_id=search_ref_id)
        return await _awrap("xhs_note_open_from_search", session_id, lambda: store.open_from_search(session_id, request.token, request.search_ref_id))

    @mcp.tool(annotations=write)
    async def xhs_note_open_by_xsec(session_id: str, token: str, note_id: str, xsec_token: str, xsec_source: XsecSource = "pc_search") -> dict[str, Any]:
        request = OpenNoteByXsecRequest(token=token, note_id=note_id, xsec_token=xsec_token, xsec_source=xsec_source)
        return await _awrap("xhs_note_open_by_xsec", session_id, lambda: store.open_by_xsec(session_id, token, request))

    @mcp.tool(annotations=write)
    async def xhs_comment_fetch_root(session_id: str, token: str, note_handle: str | None = None, cursor: str | None = None, limit: int = 20) -> dict[str, Any]:
        request = FetchRootCommentsRequest(token=token, note_handle=note_handle, cursor=cursor, limit=limit)
        return await _awrap("xhs_comment_fetch_root", session_id, lambda: store.root_comments(session_id, token, request.note_handle, request.cursor, request.limit))

    @mcp.tool(annotations=write)
    async def xhs_comment_fetch_sub(session_id: str, token: str, root_comment_handle: str, cursor: str | None = None, limit: int = 10) -> dict[str, Any]:
        request = FetchSubCommentsRequest(token=token, root_comment_handle=root_comment_handle, cursor=cursor, limit=limit)
        return await _awrap("xhs_comment_fetch_sub", session_id, lambda: store.sub_comments(session_id, token, request.root_comment_handle, request.cursor, request.limit))

    @mcp.tool(annotations=read)
    def xhs_diagnostics_get(session_id: str, token: str, diagnostics_ref: str | None = None) -> dict[str, Any]:
        return _wrap("xhs_diagnostics_get", lambda: _diagnostics(store, session_id, token, diagnostics_ref), session_id=session_id)

    @mcp.tool(annotations=destructive)
    def xhs_admin_force_unbind(session_id: str, admin_token: str) -> dict[str, Any]:
        return _wrap("xhs_admin_force_unbind", lambda: _admin_force_unbind(store, session_id, admin_token), session_id=session_id)

    @mcp.tool(annotations=destructive)
    async def xhs_admin_destroy_session(session_id: str, admin_token: str) -> dict[str, Any]:
        return await _awrap("xhs_admin_destroy_session", session_id, lambda: _admin_destroy(store, session_id, admin_token))


def _wrap(operation: str, fn: Callable[[], dict[str, Any]], *, session_id: str | None = None) -> dict[str, Any]:
    try:
        return fn()
    except InterfaceError as exc:
        return failure(operation, exc, session_id=session_id)


async def _awrap(operation: str, session_id: str | None, fn: Callable[[], Coroutine[Any, Any, dict[str, Any]]]) -> dict[str, Any]:
    try:
        return success(operation, await fn(), session_id=session_id)
    except InterfaceError as exc:
        return failure(operation, exc, session_id=session_id)


def _login_request(token: str, action: str, cookie: str | None, phone: str | None, code: str | None) -> Any:
    if action == "cookie":
        return CookieLoginActionRequest(token=token, action="cookie", cookie=cookie or "")
    if action == "qrcode":
        return QrcodeLoginActionRequest(token=token, action="qrcode")
    if action == "phone_start":
        return PhoneStartLoginActionRequest(token=token, action="phone_start", phone=phone or "")
    if action == "phone_submit":
        return PhoneSubmitLoginActionRequest(token=token, action="phone_submit", code=code or "")
    raise InterfaceError("invalid_request", details={"action": action})


def _unbind(store: SessionStore, session_id: str, token: str) -> dict[str, Any]:
    store.unbind(session_id, token)
    return success("xhs_session_unbind", {}, session_id=session_id)


def _diagnostics(store: SessionStore, session_id: str, token: str, diagnostics_ref: str | None) -> dict[str, Any]:
    store.require_token(session_id, token)
    return success("xhs_diagnostics_get", {"session_id": session_id, "diagnostics_ref": diagnostics_ref, "context": {}}, session_id=session_id)


def _admin_force_unbind(store: SessionStore, session_id: str, admin_token: str) -> dict[str, Any]:
    _require_admin(admin_token)
    store.force_unbind(session_id)
    return success("xhs_admin_force_unbind", {}, session_id=session_id)


async def _admin_destroy(store: SessionStore, session_id: str, admin_token: str) -> dict[str, Any]:
    _require_admin(admin_token)
    await store.destroy(session_id)
    return {}


def _require_admin(admin_token: str) -> None:
    if admin_token != ADMIN_TOKEN:
        raise InterfaceError("admin_unauthorized")
