from __future__ import annotations

import asyncio
import secrets
from pathlib import Path
from typing import Any

from interface_layer.runtime.base import RuntimeBackend, RuntimeBackendError
from interface_layer.runtime.error_mapper import to_interface_error

from .errors import InterfaceError
from .session_persistence import SessionPersistence
from .session_record import SessionRecord, _now


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def _note_id(payload: dict[str, Any]) -> str:
    return str(payload.get("note_id") or payload.get("id") or "")


def _note_token(payload: dict[str, Any]) -> str:
    return str(payload.get("xsec_token") or payload.get("note_token") or "")


class SessionStore:
    def __init__(self, runtime: RuntimeBackend, *, profile_root: Path) -> None:
        self._runtime = runtime
        self._profile_root = profile_root
        self._persistence = SessionPersistence(profile_root)
        self._sessions: dict[str, SessionRecord] = {item.session_id: item for item in self._persistence.load()}
        self._lock = asyncio.Lock()

    def list_sessions(self, bound: bool | None = None, status: str | None = None) -> list[dict[str, Any]]:
        records = list(self._sessions.values())
        if bound is not None:
            records = [item for item in records if item.bound is bound]
        if status is not None:
            records = [item for item in records if item.status == status]
        return [item.public_state() for item in records]

    def create_session(self, purpose: str | None, options: dict[str, Any] | None = None) -> dict[str, Any]:
        session_id = _id("sess")
        user_data_dir = self._profile_root / session_id
        user_data_dir.mkdir(parents=True, exist_ok=True)
        record = SessionRecord(
            session_id=session_id,
            purpose=purpose,
            user_data_dir=str(user_data_dir),
            runtime_options=dict(options or {}),
        )
        self._sessions[session_id] = record
        self._save(record)
        data = {"session_id": session_id, "status": record.status}
        if purpose is not None:
            data["purpose"] = purpose
        return data

    def get(self, session_id: str) -> SessionRecord:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            raise InterfaceError("session_not_found") from exc

    async def bind(self, session_id: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        async with self._lock:
            record = self.get(session_id)
            if record.bound:
                raise InterfaceError("session_busy")
            record.runtime_options.update(dict(options or {}))
            if not record.runtime_session_id:
                payload = self._runtime_payload(record)
                try:
                    runtime_state = await self._runtime.create_session(payload)
                except RuntimeBackendError as exc:
                    raise to_interface_error(exc, operation="bind") from exc
                record.runtime_session_id = str(runtime_state.get("runtime_session_id") or "")
            record.token = _id("btok")
            record.bound = True
            record.status = "bound"
            record.updated_at = _now()
            self._save(record)
            return {"session_id": session_id, "token": record.token, "status": record.status}

    def unbind(self, session_id: str, token: str) -> None:
        record = self.require_token(session_id, token)
        record.bound = False
        record.token = None
        record.status = "idle"
        record.updated_at = _now()
        self._save(record)

    def force_unbind(self, session_id: str) -> None:
        record = self.get(session_id)
        record.bound = False
        record.token = None
        record.status = "idle"
        record.updated_at = _now()
        self._save(record)

    async def destroy(self, session_id: str) -> None:
        record = self.get(session_id)
        if record.bound:
            raise InterfaceError("session_busy")
        if record.runtime_session_id:
            try:
                await self._runtime.close_session(record.runtime_session_id)
            except RuntimeBackendError as exc:
                raise to_interface_error(exc) from exc
        del self._sessions[session_id]
        self._persistence.delete(session_id)

    def require_token(self, session_id: str, token: str) -> SessionRecord:
        record = self.get(session_id)
        if not record.bound or record.token != token:
            raise InterfaceError("invalid_session_token")
        return record

    async def run_login_action(self, session_id: str, request: Any) -> dict[str, Any]:
        record = self.require_token(session_id, request.token)
        payload = request.model_dump(exclude_none=True)
        try:
            record.login = await self._runtime.run_login_action(self._runtime_id(record), payload)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        runtime_session_id = str(record.login.pop("_runtime_session_id", "") or "")
        if runtime_session_id:
            record.runtime_session_id = runtime_session_id
        record.updated_at = _now()
        self._save(record)
        return record.login

    async def get_login_status(self, session_id: str, token: str | None = None) -> dict[str, Any]:
        record = self.get(session_id)
        if token:
            self.require_token(session_id, token)
        if not record.runtime_session_id:
            return record.login
        try:
            record.login = await self._runtime.get_login_status(record.runtime_session_id)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        record.updated_at = _now()
        self._save(record)
        return record.login

    async def search_posts(self, session_id: str, token: str, request: Any) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        if record.login.get("state") == "risk_blocked" or record.login.get("risk_triggered"):
            raise InterfaceError("risk_blocked", details={"login": record.login})
        if record.login.get("state") != "ready":
            raise InterfaceError("login_required")
        payload = request.model_dump(exclude={"token"}, exclude_none=True)
        try:
            result = await self._runtime.search_posts(self._runtime_id(record), payload)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        record.search_refs = {}
        items = [self._remember_search_item(record, item, index) for index, item in enumerate(result.get("items", []))]
        record.current_context = {"type": "search", "keyword": payload["keyword"]}
        record.updated_at = _now()
        self._save(record)
        return {**result, "items": items}

    async def open_from_search(self, session_id: str, token: str, search_ref_id: str) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        if record.current_context.get("type") != "search":
            raise InterfaceError("stale_context")
        item = record.search_refs.get(search_ref_id)
        if item is None:
            raise InterfaceError("stale_context")
        try:
            result = await self._runtime.open_note_from_search(self._runtime_id(record), item)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        return self._set_note(record, result, item)

    async def open_by_xsec(self, session_id: str, token: str, request: Any) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        payload = request.model_dump(exclude={"token"}, exclude_none=True)
        try:
            result = await self._runtime.open_note_by_xsec(self._runtime_id(record), payload)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        return self._set_note(record, result, payload)

    async def root_comments(self, session_id: str, token: str, note_handle: str | None, cursor: str | None, limit: int) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        note_context = self._current_note(record, note_handle)
        payload = {**note_context, "cursor": cursor or "", "limit": limit}
        try:
            result = await self._runtime.fetch_root_comments(self._runtime_id(record), payload)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        comments = [self._remember_root_comment(record, item) for item in result.get("comments", [])]
        return {**result, "note_handle": note_context["note_handle"], "comments": comments}

    async def sub_comments(self, session_id: str, token: str, root_comment_handle: str, cursor: str | None, limit: int) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        root_comment = record.root_comment_handles.get(root_comment_handle)
        if root_comment is None:
            raise InterfaceError("invalid_context")
        note_context = self._current_note(record, None)
        payload = {**note_context, "root_comment_id": root_comment["root_comment_id"], "cursor": cursor or "", "limit": limit}
        try:
            result = await self._runtime.fetch_sub_comments(self._runtime_id(record), payload)
        except RuntimeBackendError as exc:
            raise to_interface_error(exc) from exc
        normalized = dict(result)
        if "comments" not in normalized and "subComments" in normalized:
            normalized["comments"] = normalized["subComments"]
        return {**normalized, "root_comment_handle": root_comment_handle}

    @staticmethod
    def _runtime_payload(record: SessionRecord) -> dict[str, Any]:
        payload = dict(record.runtime_options)
        attach_settings = dict(payload.get("attach_settings") or {})
        attach_settings.pop("user_data_dir", None)
        payload.update(
            {
                "session_id": record.session_id,
                "purpose": record.purpose,
                "user_data_dir": record.user_data_dir,
                "attach_settings": attach_settings,
            }
        )
        return payload

    @staticmethod
    def _runtime_id(record: SessionRecord) -> str:
        if not record.runtime_session_id:
            raise InterfaceError("backend_unavailable")
        return record.runtime_session_id

    @staticmethod
    def _remember_search_item(record: SessionRecord, item: dict[str, Any], index: int) -> dict[str, Any]:
        search_ref_id = _id("sref")
        normalized = {**item, "result_index": item.get("result_index", index), "search_ref_id": search_ref_id}
        record.search_refs[search_ref_id] = normalized
        return normalized

    def _set_note(self, record: SessionRecord, result: dict[str, Any], source_payload: dict[str, Any]) -> dict[str, Any]:
        note = dict(result.get("note") or {})
        note_id = _note_id(note) or _note_id(source_payload)
        note_token = _note_token(note) or _note_token(source_payload)
        note_handle = _id("noteh")
        record.current_context = {"type": "note", "note_handle": note_handle, "note_id": note_id, "note_token": note_token}
        record.root_comment_handles.clear()
        record.updated_at = _now()
        self._save(record)
        return {"note_handle": note_handle, **result}

    def _save(self, record: SessionRecord) -> None:
        self._persistence.save(record)

    @staticmethod
    def _current_note(record: SessionRecord, note_handle: str | None) -> dict[str, Any]:
        current = record.current_context
        if current.get("type") != "note":
            raise InterfaceError("invalid_context")
        if note_handle is not None and note_handle != current.get("note_handle"):
            raise InterfaceError("invalid_context")
        return {
            "note_handle": str(current.get("note_handle") or ""),
            "note_id": str(current.get("note_id") or ""),
            "note_token": str(current.get("note_token") or ""),
        }

    @staticmethod
    def _remember_root_comment(record: SessionRecord, item: dict[str, Any]) -> dict[str, Any]:
        root_comment_id = str(item.get("comment_id") or item.get("id") or "")
        handle = _id("rch")
        record.root_comment_handles[handle] = {"root_comment_id": root_comment_id, "comment": item}
        return {**item, "root_comment_handle": handle}
