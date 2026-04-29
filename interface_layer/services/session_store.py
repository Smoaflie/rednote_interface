from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from .errors import InterfaceError


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


@dataclass
class SessionRecord:
    session_id: str
    purpose: str | None
    status: str = "created"
    bound: bool = False
    token: str | None = None
    login: dict[str, Any] = field(default_factory=lambda: {"state": "not_started", "required_action": "none"})
    current_context: dict[str, Any] = field(default_factory=dict)
    search_refs: dict[str, dict[str, Any]] = field(default_factory=dict)
    root_comment_handles: set[str] = field(default_factory=set)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def public_state(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "session_id": self.session_id,
            "status": self.status,
            "bound": self.bound,
            "login": self.login,
            "current_context": self.current_context,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if self.purpose is not None:
            result["purpose"] = self.purpose
        return result


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionRecord] = {}

    def list_sessions(self, bound: bool | None = None, status: str | None = None) -> list[dict[str, Any]]:
        records = list(self._sessions.values())
        if bound is not None:
            records = [item for item in records if item.bound is bound]
        if status is not None:
            records = [item for item in records if item.status == status]
        return [item.public_state() for item in records]

    def create_session(self, purpose: str | None) -> dict[str, Any]:
        session_id = _id("sess")
        record = SessionRecord(session_id=session_id, purpose=purpose)
        self._sessions[session_id] = record
        data = {"session_id": session_id, "status": record.status}
        if purpose is not None:
            data["purpose"] = purpose
        return data

    def get(self, session_id: str) -> SessionRecord:
        try:
            return self._sessions[session_id]
        except KeyError as exc:
            raise InterfaceError("session_not_found") from exc

    def bind(self, session_id: str) -> dict[str, Any]:
        record = self.get(session_id)
        if record.bound:
            raise InterfaceError("session_busy")
        record.token = _id("btok")
        record.bound = True
        record.status = "bound"
        record.updated_at = _now()
        return {"session_id": session_id, "token": record.token, "status": record.status}

    def unbind(self, session_id: str, token: str) -> None:
        record = self.require_token(session_id, token)
        record.bound = False
        record.token = None
        record.status = "idle"
        record.updated_at = _now()

    def force_unbind(self, session_id: str) -> None:
        record = self.get(session_id)
        record.bound = False
        record.token = None
        record.status = "idle"
        record.updated_at = _now()

    def destroy(self, session_id: str) -> None:
        record = self.get(session_id)
        if record.bound:
            raise InterfaceError("session_busy")
        del self._sessions[session_id]

    def require_token(self, session_id: str, token: str) -> SessionRecord:
        record = self.get(session_id)
        if not record.bound or record.token != token:
            raise InterfaceError("invalid_session_token")
        return record

    def run_login_action(self, session_id: str, request: Any) -> dict[str, Any]:
        record = self.require_token(session_id, request.token)
        if request.action == "cookie":
            record.login = {"state": "ready", "required_action": "none"}
        elif request.action == "qrcode":
            record.login = self._next_qr_challenge(record)
        elif request.action == "phone_start":
            record.login = {"state": "waiting_sms", "required_action": "submit_sms_code"}
        elif request.action == "phone_submit":
            record.login = {"state": "ready", "required_action": "none"}
        record.updated_at = _now()
        return record.login

    def _next_qr_challenge(self, record: SessionRecord) -> dict[str, Any]:
        previous = record.login.get("challenge") if isinstance(record.login, dict) else None
        sequence = int(previous.get("sequence", 0)) + 1 if previous else 1
        challenge_type = "login_qr" if sequence == 1 else "security_qr"
        issued = datetime.now(UTC).replace(microsecond=0)
        expires = issued + timedelta(minutes=2)
        return {
            "state": "waiting_qr_scan",
            "required_action": "scan_qr",
            "challenge": {
                "challenge_id": _id("qrch"),
                "type": challenge_type,
                "sequence": sequence,
                "status": "pending",
                "image_base64": "iVBORw0KGgoAAAANSUhEUgAA...",
                "image_mime": "image/png",
                "issued_at": issued.isoformat().replace("+00:00", "Z"),
                "expires_at": expires.isoformat().replace("+00:00", "Z"),
            },
        }

    def search_posts(self, session_id: str, token: str, keyword: str) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        if record.login.get("state") != "ready":
            raise InterfaceError("login_required")
        search_ref_id = _id("sref")
        item = {
            "search_ref_id": search_ref_id,
            "result_index": 0,
            "note_id": "65f0example",
            "title": f"{keyword} 示例笔记",
            "author": {"nickname": "demo"},
        }
        record.search_refs = {search_ref_id: item}
        record.current_context = {"type": "search", "keyword": keyword}
        record.updated_at = _now()
        return {"keyword": keyword, "items": [item]}

    def open_from_search(self, session_id: str, token: str, search_ref_id: str) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        item = record.search_refs.get(search_ref_id)
        if item is None:
            raise InterfaceError("stale_context")
        return self._set_note(record, "search_ref", item["note_id"], item["title"])

    def open_by_xsec(self, session_id: str, token: str, note_id: str) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        return self._set_note(record, "xsec", note_id, "xsec note")

    def _set_note(self, record: SessionRecord, source: str, note_id: str, title: str) -> dict[str, Any]:
        note_handle = _id("noteh")
        record.current_context = {"type": "note", "note_handle": note_handle, "note_id": note_id}
        record.root_comment_handles.clear()
        record.updated_at = _now()
        return {"note_handle": note_handle, "source": source, "note": {"note_id": note_id, "title": title}}

    def root_comments(self, session_id: str, token: str, note_handle: str | None) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        current = record.current_context.get("note_handle")
        if not current or (note_handle is not None and note_handle != current):
            raise InterfaceError("invalid_context")
        handle = _id("rch")
        record.root_comment_handles = {handle}
        return {
            "note_handle": current,
            "comments": [{"root_comment_handle": handle, "comment_id": "c_demo", "content": "demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }

    def sub_comments(self, session_id: str, token: str, root_comment_handle: str) -> dict[str, Any]:
        record = self.require_token(session_id, token)
        if root_comment_handle not in record.root_comment_handles:
            raise InterfaceError("invalid_context")
        return {
            "root_comment_handle": root_comment_handle,
            "comments": [{"comment_id": "sc_demo", "content": "sub demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }
