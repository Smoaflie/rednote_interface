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

        state_dir = parent_root / "interface-layer" / "runtime_data"
        self._account_pool = AccountPoolService(state_file=str(state_dir / "account_pool.json"))
        self._service = XhsRuntimeService(
            account_pool=self._account_pool,
            state_file=str(state_dir / "xhs_runtime_sessions.json"),
        )
        self._imports: dict[str, Any] = {}
        self._pending_sessions: dict[str, dict[str, Any]] = {}

    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not str(payload.get("account_id") or "").strip():
            pending_id = f"pending:{payload['session_id']}"
            self._pending_sessions[pending_id] = dict(payload)
            return {"runtime_session_id": pending_id, "status": "waiting_cookie"}
        try:
            record = await self._create_runtime_session(payload)
            return {"runtime_session_id": record.session_id, "status": record.status}
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def close_session(self, runtime_session_id: str) -> None:
        if runtime_session_id.startswith("pending:"):
            self._pending_sessions.pop(runtime_session_id, None)
            return None
        try:
            await self._service.close_session(runtime_session_id)
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("action") == "cookie":
            return await self._login_by_cookie(runtime_session_id, payload)
        if payload.get("action") in {"qrcode", "phone_start", "phone_submit"}:
            raise RuntimeBackendError("not_supported", "login action is not implemented by original runtime yet")
        return await self.get_login_status(runtime_session_id)

    async def get_login_status(self, runtime_session_id: str) -> dict[str, Any]:
        if runtime_session_id.startswith("pending:"):
            return {"state": "waiting_cookie", "required_action": "cookie"}
        try:
            result = await self._service.get_login_state(runtime_session_id)
            data = dict(result.get("data") or {})
            if not data:
                data = {"state": result.get("state", "unknown")}
            return self._normalize_login_state(data)
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def _login_by_cookie(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        cookie = str(payload.get("cookie") or "").strip()
        cookie_dict = parse_cookie_header(cookie)
        require_cookie_keys(cookie_dict)
        try:
            account = await self._account_pool.upsert_account(
                cookie=cookie,
                login_type="cookie",
                status="available",
                status_reason="provided_by_interface_login",
            )
            if runtime_session_id.startswith("pending:"):
                pending = self._pending_sessions.pop(runtime_session_id)
                pending["account_id"] = account.account_id
                pending["attach_settings"] = {**dict(pending.get("attach_settings") or {}), "cookie": cookie}
                await self._close_existing_account_sessions(account.account_id)
                record = await self._create_runtime_session(pending)
                status = await self.get_login_status(record.session_id)
                status["_runtime_session_id"] = record.session_id
                return status
            status = await self.get_login_status(runtime_session_id)
            status["_runtime_session_id"] = runtime_session_id
            return status
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def _close_existing_account_sessions(self, account_id: str) -> None:
        for record in await self._service.list_sessions():
            if str(getattr(record, "account_id", "") or "") != account_id:
                continue
            if str(getattr(record, "status", "") or "") == "closed":
                continue
            try:
                await self._service.close_session(record.session_id)
            except Exception:
                continue

    async def search_posts(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            SearchInput = self._import("xhs_runtime.contracts.search", "SearchInput")
            return await self._service.search(runtime_session_id, SearchInput(**payload))
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def open_note_from_search(self, runtime_session_id: str, search_item: dict[str, Any]) -> dict[str, Any]:
        return await self._open_note(runtime_session_id, search_item, from_search=True)

    async def open_note_by_xsec(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._open_note(runtime_session_id, payload, from_search=False)

    async def fetch_root_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            NoteCommentsInput = self._import("xhs_runtime.contracts.note", "NoteCommentsInput")
            return await self._service.get_note_comments(
                runtime_session_id,
                NoteCommentsInput(**self._select_note_fields(payload, {"note_id", "note_token", "cursor", "limit"})),
            )
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def fetch_sub_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            SubCommentsInput = self._import("xhs_runtime.contracts.note", "SubCommentsInput")
            return await self._service.get_sub_comments(
                runtime_session_id,
                SubCommentsInput(**self._select_note_fields(payload, {"note_id", "note_token", "root_comment_id", "cursor", "limit"})),
            )
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def _open_note(self, runtime_session_id: str, payload: dict[str, Any], *, from_search: bool) -> dict[str, Any]:
        try:
            NoteOpenInput = self._import("xhs_runtime.contracts.note", "NoteOpenInput")
            note_input = NoteOpenInput(
                note_id=str(payload.get("note_id") or payload.get("id") or ""),
                note_token=str(payload.get("xsec_token") or payload.get("note_token") or ""),
                note_url=str(payload.get("note_url") or ""),
                result_index=int(payload.get("result_index") or 0),
            )
            if from_search:
                return await self._service.open_note_from_search(runtime_session_id, note_input)
            return await self._service.open_note(runtime_session_id, note_input)
        except Exception as exc:
            self._raise_runtime_error(exc)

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
            backend_mode=str(payload.get("backend_mode") or "api"),
            debug_bypass=bool(payload.get("debug_bypass", False)),
            account_id=str(payload.get("account_id") or ""),
            attach_settings=attach_settings,
        )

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

    async def _create_runtime_session(self, payload: dict[str, Any]) -> Any:
        timeout = float(os.getenv("XHS_INTERFACE_RUNTIME_INIT_TIMEOUT", "45") or "45")
        try:
            return await asyncio.wait_for(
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
