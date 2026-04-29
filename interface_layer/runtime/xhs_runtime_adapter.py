from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from interface_layer.runtime.base import RuntimeBackendError


def build_attach_settings(raw_settings: dict[str, Any], user_data_dir: str) -> dict[str, Any]:
    attach_settings = dict(raw_settings or {})
    attach_settings["user_data_dir"] = str(user_data_dir or "")
    return attach_settings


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
        self._service = XhsRuntimeService(
            account_pool=AccountPoolService(state_file=str(state_dir / "account_pool.json")),
            state_file=str(state_dir / "xhs_runtime_sessions.json"),
        )
        self._imports: dict[str, Any] = {}

    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            SessionCreateInput = self._import("xhs_runtime.contracts.session", "SessionCreateInput")
            attach_settings = build_attach_settings(
                dict(payload.get("attach_settings") or {}),
                str(payload.get("user_data_dir") or ""),
            )
            record = await self._service.create_session(
                SessionCreateInput(
                    backend_mode=str(payload.get("backend_mode") or "api"),
                    debug_bypass=bool(payload.get("debug_bypass", False)),
                    account_id=str(payload.get("account_id") or ""),
                    attach_settings=attach_settings,
                )
            )
            return {"runtime_session_id": record.session_id, "status": record.status}
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def close_session(self, runtime_session_id: str) -> None:
        try:
            await self._service.close_session(runtime_session_id)
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("action") == "cookie":
            return {"state": "ready", "required_action": "none"}
        if payload.get("action") in {"qrcode", "phone_start", "phone_submit"}:
            raise RuntimeBackendError("not_supported", "login action is not implemented by original runtime yet")
        return await self.get_login_status(runtime_session_id)

    async def get_login_status(self, runtime_session_id: str) -> dict[str, Any]:
        try:
            result = await self._service.get_login_state(runtime_session_id)
            data = dict(result.get("data") or {})
            if not data:
                data = {"state": result.get("state", "unknown")}
            data.setdefault("required_action", "none")
            return data
        except Exception as exc:
            self._raise_runtime_error(exc)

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
            return await self._service.get_note_comments(runtime_session_id, NoteCommentsInput(**payload))
        except Exception as exc:
            self._raise_runtime_error(exc)

    async def fetch_sub_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            SubCommentsInput = self._import("xhs_runtime.contracts.note", "SubCommentsInput")
            return await self._service.get_sub_comments(runtime_session_id, SubCommentsInput(**payload))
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

    @staticmethod
    def _raise_runtime_error(exc: Exception) -> None:
        if isinstance(exc, RuntimeBackendError):
            raise exc
        code = str(getattr(exc, "code", "") or "backend_error")
        message = str(getattr(exc, "message", "") or str(exc))
        details = dict(getattr(exc, "diagnostics", {}) or {})
        raise RuntimeBackendError(code, message, details) from exc
