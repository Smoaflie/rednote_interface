from __future__ import annotations

import asyncio
import json
import os
import sys
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from interface_layer.runtime.base import RuntimeBackendError
from interface_layer.runtime.browser_profile import BrowserProfile, launch_browser_profile
from interface_layer.runtime.session_state import RuntimeSessionState


def discover_cdp_candidates() -> list[str]:
    try:
        from tools.cdp_endpoint import discover_cdp_candidates as discover

        return discover()
    except Exception:
        return ["http://127.0.0.1:9222"]


def build_attach_settings(raw_settings: dict[str, Any], user_data_dir: str) -> dict[str, Any]:
    attach_settings = dict(raw_settings or {})
    attach_settings["user_data_dir"] = str(user_data_dir or "")
    cdp_url = str(attach_settings.get("cdp_url") or "").strip()
    if cdp_url and not cdp_url.startswith(("ws://", "wss://")):
        attach_settings["cdp_url"] = websocket_cdp_url(cdp_url)
    return attach_settings


def websocket_cdp_url(cdp_url: str) -> str:
    normalized = str(cdp_url or "").strip().rstrip("/")
    if not normalized or normalized.startswith(("ws://", "wss://")):
        return normalized
    with urlopen(normalized + "/json/version", timeout=3) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return str(payload.get("webSocketDebuggerUrl") or normalized)


def parse_cookie_header(cookie: str) -> dict[str, str]:
    parsed = SimpleCookie()
    parsed.load(str(cookie or ""))
    return {key: morsel.value for key, morsel in parsed.items()}


def require_cookie_keys(cookie_dict: dict[str, str]) -> None:
    missing = [key for key in ("a1", "web_session") if not str(cookie_dict.get(key) or "").strip()]
    if missing:
        raise RuntimeBackendError("missing_params", f"cookie missing required keys: {', '.join(missing)}", {"missing": missing})


class XhsRuntimeAdapter:
    def __init__(self, *, parent_root: Path) -> None:
        root = str(parent_root)
        if root not in sys.path:
            sys.path.insert(0, root)
        try:
            from api.services.account_pool import AccountPoolService
            from xhs_runtime import XhsRuntimeService
        except Exception as exc:
            raise RuntimeBackendError("backend_unavailable", "original runtime imports failed", {"error": str(exc)}) from exc

        self._account_pool = AccountPoolService(state_file="")
        self._service = XhsRuntimeService(
            account_pool=self._account_pool,
            state_file="",
        )
        self._imports: dict[str, Any] = {}

    async def create_session(self, payload: dict[str, Any]) -> "XhsRuntimeSession":
        return XhsRuntimeSession(self, payload)

    def _import(self, module_name: str, name: str) -> Any:
        key = f"{module_name}:{name}"
        if key not in self._imports:
            module = __import__(module_name, fromlist=[name])
            self._imports[key] = getattr(module, name)
        return self._imports[key]

    def _build_create_input(self, payload: dict[str, Any]) -> Any:
        SessionCreateInput = self._import("xhs_runtime.contracts.session", "SessionCreateInput")
        attach_settings = build_attach_settings(
            dict(payload.get("attach_settings") or {}),
            str(payload.get("user_data_dir") or ""),
        )
        attach_settings = self._with_browser_websocket(attach_settings)
        return SessionCreateInput(
            session_id=str(payload["session_id"]),
            backend_mode=str(payload.get("backend_mode") or "api"),
            debug_bypass=bool(payload.get("debug_bypass", False)),
            account_id=str(payload.get("account_id") or ""),
            attach_settings=attach_settings,
        )

    async def _create_runtime_session(self, payload: dict[str, Any]) -> None:
        timeout = float(os.getenv("XHS_INTERFACE_RUNTIME_INIT_TIMEOUT", "45") or "45")
        try:
            await asyncio.wait_for(
                self._service.create_session(self._build_create_input(payload)),
                timeout=timeout,
            )
        except TimeoutError as exc:
            raise RuntimeBackendError(
                "backend_unavailable",
                f"runtime initialization timed out after {timeout:g}s",
                {"timeout_seconds": timeout},
            ) from exc

    @staticmethod
    def _select_note_fields(payload: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
        return {key: value for key, value in dict(payload or {}).items() if key in allowed}

    @staticmethod
    def _with_browser_websocket(attach_settings: dict[str, Any]) -> dict[str, Any]:
        if str(attach_settings.get("cdp_url") or "").strip().startswith(("ws://", "wss://")):
            return attach_settings
        cdp_port = int(attach_settings.get("cdp_port") or 0)
        candidates = [f"http://127.0.0.1:{cdp_port}"] if cdp_port > 0 else discover_cdp_candidates()
        for candidate in candidates:
            try:
                ws_url = websocket_cdp_url(candidate)
            except Exception:
                continue
            if ws_url.startswith(("ws://", "wss://")):
                attach_settings["cdp_url"] = ws_url
                attach_settings.pop("cdp_port", None)
                return attach_settings
        return attach_settings

    @staticmethod
    def _normalize_login_state(data: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(data)
        if normalized.get("risk_triggered"):
            normalized["state"] = "risk_blocked"
            normalized["required_action"] = "inspect_diagnostics"
            return normalized
        if normalized.get("logged_in") is True or normalized.get("ok") is True:
            normalized["state"] = "ready"
            normalized["required_action"] = "none"
            return normalized
        normalized.setdefault("state", "login_required")
        normalized.setdefault("required_action", "cookie")
        return normalized

    @staticmethod
    def _raise_runtime_error(exc: Exception) -> None:
        if isinstance(exc, RuntimeBackendError):
            raise exc
        code = str(getattr(exc, "code", "") or "backend_error")
        message = str(getattr(exc, "message", "") or str(exc))
        details = dict(getattr(exc, "diagnostics", {}) or {})
        raise RuntimeBackendError(code, message, details) from exc


class XhsRuntimeSession:
    def __init__(self, adapter: XhsRuntimeAdapter, payload: dict[str, Any]) -> None:
        self._adapter = adapter
        self._payload = dict(payload)
        self._session_id = str(payload["session_id"])
        self._created = False
        self._browser: BrowserProfile | None = None
        self._runtime_state = RuntimeSessionState()

    def snapshot(self) -> dict[str, Any]:
        return self._runtime_state.snapshot()

    async def close(self) -> None:
        try:
            if self._created:
                await self._adapter._service.close_session(self._session_id)
                self._created = False
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)
        finally:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None

    async def run_login_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("action") == "cookie":
            return self._runtime_state.set_login(await self._login_by_cookie(payload))
        if payload.get("action") in {"qrcode", "phone_start", "phone_submit"}:
            raise RuntimeBackendError("not_supported", "login action is not implemented by original runtime yet")
        return await self.get_login_status()

    async def get_login_status(self) -> dict[str, Any]:
        if not self._created:
            await self._ensure_created()
        try:
            result = await self._adapter._service.get_login_state(self._session_id)
            data = dict(result.get("data") or {})
            if not data:
                data = {"state": result.get("state", "unknown")}
            return self._runtime_state.set_login(self._adapter._normalize_login_state(data))
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)

    async def _login_by_cookie(self, payload: dict[str, Any]) -> dict[str, Any]:
        cookie = str(payload.get("cookie") or "").strip()
        cookie_dict = parse_cookie_header(cookie)
        require_cookie_keys(cookie_dict)
        try:
            if not self._created:
                await self._ensure_created(cookie=cookie)
                return await self.get_login_status()
            SessionAttachInput = self._adapter._import("xhs_runtime.contracts.session", "SessionAttachInput")
            await self._adapter._service.attach_session(self._session_id, SessionAttachInput(attach_settings={"cookie": cookie}))
            return await self.get_login_status()
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)

    async def _ensure_created(self, *, cookie: str = "") -> None:
        if self._created:
            return
        payload = dict(self._payload)
        attach_settings = dict(payload.get("attach_settings") or {})
        if cookie:
            attach_settings["cookie"] = cookie
        if not str(attach_settings.get("cdp_url") or "").strip() and not int(attach_settings.get("cdp_port") or 0):
            self._browser = await launch_browser_profile(str(payload.get("user_data_dir") or ""))
            attach_settings["cdp_url"] = self._browser.cdp_url
        payload["attach_settings"] = attach_settings
        try:
            await self._adapter._create_runtime_session(payload)
        except Exception:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
            raise
        self._payload = payload
        self._created = True

    async def search_posts(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            SearchInput = self._adapter._import("xhs_runtime.contracts.search", "SearchInput")
            result = await self._adapter._service.search(self._session_id, SearchInput(**payload))
            return self._runtime_state.set_search_result(result, payload)
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)

    async def open_note_from_search(self, search_ref_id: str) -> dict[str, Any]:
        search_item = self._runtime_state.search_item(search_ref_id)
        result = await self._open_note(search_item, from_search=True)
        return self._runtime_state.set_note(result, search_item)

    async def open_note_by_xsec(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self._open_note(payload, from_search=False)
        return self._runtime_state.set_note(result, payload)

    async def fetch_root_comments(self, note_handle: str | None, cursor: str | None, limit: int) -> dict[str, Any]:
        note_context = self._runtime_state.note_context(note_handle)
        payload = {**note_context, "cursor": cursor or "", "limit": limit}
        try:
            NoteCommentsInput = self._adapter._import("xhs_runtime.contracts.note", "NoteCommentsInput")
            result = await self._adapter._service.get_note_comments(
                self._session_id,
                NoteCommentsInput(**self._adapter._select_note_fields(payload, {"note_id", "note_token", "cursor", "limit"})),
            )
            return self._runtime_state.set_root_comments(result, note_context)
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)

    async def fetch_sub_comments(self, root_comment_handle: str, cursor: str | None, limit: int) -> dict[str, Any]:
        payload = self._runtime_state.sub_comment_payload(root_comment_handle, cursor, limit)
        try:
            SubCommentsInput = self._adapter._import("xhs_runtime.contracts.note", "SubCommentsInput")
            result = await self._adapter._service.get_sub_comments(
                self._session_id,
                SubCommentsInput(**self._adapter._select_note_fields(payload, {"note_id", "note_token", "root_comment_id", "cursor", "limit"})),
            )
            return self._runtime_state.set_sub_comments(result, root_comment_handle)
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)

    async def _open_note(self, payload: dict[str, Any], *, from_search: bool) -> dict[str, Any]:
        try:
            NoteOpenInput = self._adapter._import("xhs_runtime.contracts.note", "NoteOpenInput")
            note_input = NoteOpenInput(
                note_id=str(payload.get("note_id") or payload.get("id") or ""),
                note_token=str(payload.get("xsec_token") or payload.get("note_token") or ""),
                note_url=str(payload.get("note_url") or ""),
                result_index=int(payload.get("result_index") or 0),
            )
            if from_search:
                return await self._adapter._service.open_note_from_search(self._session_id, note_input)
            return await self._adapter._service.open_note(self._session_id, note_input)
        except Exception as exc:
            self._adapter._raise_runtime_error(exc)
