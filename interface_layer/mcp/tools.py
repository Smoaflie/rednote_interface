from __future__ import annotations

import secrets
from typing import Any, Callable, Coroutine, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from interface_layer.models.requests import (
    CookieLoginActionRequest,
    CreateSessionRequest,
    FetchRootCommentsRequest,
    FetchSubCommentsRequest,
    OpenNoteByXsecRequest,
    OpenNoteFromSearchRequest,
    PhoneStartLoginActionRequest,
    PhoneSubmitLoginActionRequest,
    QrcodeLoginActionRequest,
    SearchFilters,
    SearchPostsRequest,
    SearchSort,
    TokenRequest,
)
from interface_layer.services.errors import InterfaceError
from interface_layer.services.session_store import SessionStore

from .schemas import failure, success


def register_tools(mcp: FastMCP, store: SessionStore) -> None:
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
    destructive = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)

    @mcp.tool(annotations=read)
    def xhs_session_list(bound: bool | None = None, status: str | None = None) -> dict[str, Any]:
        """列出 session。没有 cookie、二维码、手机号/验证码等登录信息时，先用本工具查找空闲 session，再逐个 bind 并验证登录态；列表中的 login 只作线索，不代表已验证可用。"""
        return _wrap("xhs_session_list", lambda: success("xhs_session_list", {"items": store.list_sessions(bound, status)}))

    @mcp.tool(annotations=write)
    async def xhs_session_create(purpose: str | None = None) -> dict[str, Any]:
        """创建新 session。调用前必须确认手头有登录信息，或用户明确要求新建登录 session；没有登录信息时不要调用本工具，应先遍历空闲 session。"""
        request = CreateSessionRequest(purpose=purpose)
        return await _awrap(
            "xhs_session_create",
            None,
            lambda: store.create_session(request.purpose),
        )

    @mcp.tool(annotations=write)
    async def xhs_session_bind(session_id: str) -> dict[str, Any]:
        """绑定空闲 session 并获取 token。绑定后必须立刻调用 xhs_login_get_status；只有 login.state=ready 才能继续获取数据。同一 session 的后续工具必须串行调用。任务完成、失败或放弃时必须调用 xhs_session_unbind 释放 session。"""
        return await _awrap("xhs_session_bind", session_id, lambda: store.bind(session_id))

    @mcp.tool(annotations=write)
    def xhs_session_unbind(session_id: str, token: str) -> dict[str, Any]:
        """释放已绑定 session。每次完成 MCP 任务、遇到不可恢复失败、放弃当前 session 或遍历到未 ready session 时，都必须调用本工具。"""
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
        """执行登录动作。只有用户提供对应登录信息时才调用；没有 cookie、二维码或手机号/验证码时，不要反复创建 session 试登录。同一 session 内不要与其他工具并发。任务结束或失败后记得 unbind。"""
        request = _login_request(token, action, cookie, phone, code)
        return await _awrap("xhs_login_run_action", session_id, lambda: store.run_login_action(session_id, request))

    @mcp.tool(annotations=read)
    async def xhs_login_get_status(session_id: str, token: str | None = None) -> dict[str, Any]:
        """检查登录态。这是调用数据工具前的必经步骤；只有返回 login.state=ready 的 session 才能搜索、打开帖子或获取评论。"""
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
        filters: SearchFilters | None = None,
        view: Literal["compact", "full"] = "compact",
    ) -> dict[str, Any]:
        """搜索小红书帖子。默认 view=compact；除非用户明确要求完整字段或调试原始结构，不要传 full。搜索结果只是候选帖子摘要和 note_id/xsec_token 等打开 handle，不包含完整正文、图片细节或评论；需要分析具体帖子时，必须用返回的 note_id 调用 xhs_note_open_from_search。调用前必须已验证 login.state=ready；会更新当前 session 的搜索上下文。同一 session 内不要并发搜索、打开帖子或获取评论。任务结束后必须 unbind。"""
        request = SearchPostsRequest(token=token, keyword=keyword, sort=sort, page=page, page_size=page_size, limit=limit, filters=filters or SearchFilters())
        return await _awrap("xhs_search_posts", session_id, lambda: store.search_posts(session_id, token, request, _xhs_view(view)))

    @mcp.tool(annotations=write)
    async def xhs_note_open_from_search(session_id: str, token: str, note_id: str, view: Literal["compact", "full"] = "compact") -> dict[str, Any]:
        """打开搜索结果中的帖子并获取帖子详情。默认 view=compact；除非用户明确要求完整字段或调试原始结构，不要传 full。搜索结果不能替代本工具：分析正文 desc、图片、标签、作者详情、完整互动数或后续评论前，必须先打开帖子。note_id 必须来自当前 session 最近一次 xhs_search_posts 结果；本工具会切换当前 note context，同一 session 内必须串行调用。任务结束后必须 unbind。"""
        request = OpenNoteFromSearchRequest(token=token, note_id=note_id)
        return await _awrap("xhs_note_open_from_search", session_id, lambda: store.open_from_search(session_id, request.token, request.note_id, _xhs_view(view)))

    @mcp.tool(annotations=write)
    async def xhs_note_open_by_xsec(session_id: str, token: str, note_id: str, xsec_token: str, view: Literal["compact", "full"] = "compact") -> dict[str, Any]:
        """通过 note_id 和 xsec_token 打开帖子并获取帖子详情。默认 view=compact；除非用户明确要求完整字段或调试原始结构，不要传 full。用于已有可靠 note_id/xsec_token 的场景；若 note_id 来自刚搜索的结果，优先调用 xhs_note_open_from_search。xsec_token 是短期上下文值，必须与当前 note_id 和 session 匹配；本工具会切换当前 note context，必须串行调用。任务结束后必须 unbind。"""
        request = OpenNoteByXsecRequest(token=token, note_id=note_id, xsec_token=xsec_token)
        return await _awrap("xhs_note_open_by_xsec", session_id, lambda: store.open_by_xsec(session_id, token, request, _xhs_view(view)))

    @mcp.tool(annotations=write)
    async def xhs_comment_fetch_root(session_id: str, token: str, note_id: str, cursor: str | None = None, limit: int = 10, view: Literal["compact", "full"] = "compact") -> dict[str, Any]:
        """获取当前已打开帖子的根评论。默认 view=compact；除非用户明确要求完整字段或调试原始结构，不要传 full。必须先用 xhs_note_open_from_search 或 xhs_note_open_by_xsec 打开当前 note_id 对应的帖子；搜索结果本身不能直接获取评论。cursor 只能沿用本工具返回的下一页游标。同一 session 内不要并发请求评论页或切换帖子。任务结束后必须 unbind。"""
        request = FetchRootCommentsRequest(token=token, note_id=note_id, cursor=cursor, limit=limit)
        return await _awrap("xhs_comment_fetch_root", session_id, lambda: store.root_comments(session_id, token, request.note_id, request.cursor, request.limit, _xhs_view(view)))

    @mcp.tool(annotations=write)
    async def xhs_comment_fetch_sub(session_id: str, token: str, root_comment_id: str, cursor: str | None = None, limit: int = 5, view: Literal["compact", "full"] = "compact") -> dict[str, Any]:
        """获取当前已打开帖子下某条根评论的子评论。默认 view=compact；除非用户明确要求完整字段或调试原始结构，不要传 full。root_comment_id 必须来自当前 session 最近一次 xhs_comment_fetch_root 结果；搜索结果或帖子详情不会提供可直接分页的子评论上下文。cursor 只能沿用本工具返回的下一页游标。同一 session 内不要并发请求子评论、根评论或切换帖子。任务结束后必须 unbind。"""
        request = FetchSubCommentsRequest(token=token, root_comment_id=root_comment_id, cursor=cursor, limit=limit)
        return await _awrap("xhs_comment_fetch_sub", session_id, lambda: store.sub_comments(session_id, token, request.root_comment_id, request.cursor, request.limit, _xhs_view(view)))

    @mcp.tool(annotations=read)
    def xhs_diagnostics_get(session_id: str, token: str, diagnostics_ref: str | None = None) -> dict[str, Any]:
        """读取诊断信息。需要当前 session 的有效 token；用于排查失败原因，不会替代登录验证，也不会让未 ready session 可用。排查结束后必须 unbind。"""
        return _wrap("xhs_diagnostics_get", lambda: _diagnostics(store, session_id, token, diagnostics_ref), session_id=session_id)

    @mcp.tool(annotations=destructive)
    def xhs_admin_force_unbind(session_id: str, admin_token: str) -> dict[str, Any]:
        """管理员强制解绑 session。只有用户明确要求管理恢复并提供 admin_token 时使用；不要用它接管普通 bound session。"""
        return _wrap("xhs_admin_force_unbind", lambda: _admin_force_unbind(store, session_id, admin_token), session_id=session_id)

    @mcp.tool(annotations=destructive)
    async def xhs_admin_destroy_session(session_id: str, admin_token: str) -> dict[str, Any]:
        """管理员销毁 session。破坏性操作，只能在用户明确要求删除并提供 admin_token 时使用；不要作为登录失败或搜索失败的重试手段。"""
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


def _xhs_view(view: str) -> Literal["compact", "full"]:
    if view in {"compact", "full"}:
        return view
    raise InterfaceError("invalid_request", details={"view": view})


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
    store.verify_token(session_id, token)
    return success("xhs_diagnostics_get", {"session_id": session_id, "diagnostics_ref": diagnostics_ref, "context": {}}, session_id=session_id)


def _admin_force_unbind(store: SessionStore, session_id: str, admin_token: str) -> dict[str, Any]:
    _require_admin(store, admin_token)
    store.force_unbind(session_id)
    return success("xhs_admin_force_unbind", {}, session_id=session_id)


async def _admin_destroy(store: SessionStore, session_id: str, admin_token: str) -> dict[str, Any]:
    _require_admin(store, admin_token)
    await store.destroy(session_id)
    return {}


def _require_admin(store: SessionStore, admin_token: str) -> None:
    expected_token = getattr(store, "admin_token", "")
    if not admin_token or not expected_token or not secrets.compare_digest(admin_token, expected_token):
        raise InterfaceError("admin_unauthorized")
