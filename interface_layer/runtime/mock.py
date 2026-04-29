from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


class MockRuntime:
    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}

    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        runtime_session_id = f"mock_{payload['session_id']}"
        self._sessions[runtime_session_id] = {
            "login": {"state": "not_started", "required_action": "none"},
            "qr_sequence": 0,
            "profile": payload.get("user_data_dir", ""),
        }
        return {"runtime_session_id": runtime_session_id, "status": "home"}

    async def close_session(self, runtime_session_id: str) -> None:
        self._sessions.pop(runtime_session_id, None)

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        state = self._sessions[runtime_session_id]
        action = payload.get("action")
        if action == "cookie":
            state["login"] = {"state": "ready", "required_action": "none"}
        elif action == "qrcode":
            state["qr_sequence"] += 1
            state["login"] = self._qr_challenge(state["qr_sequence"])
        elif action == "phone_start":
            state["login"] = {"state": "waiting_sms", "required_action": "submit_sms_code"}
        elif action == "phone_submit":
            state["login"] = {"state": "ready", "required_action": "none"}
        return dict(state["login"])

    async def get_login_status(self, runtime_session_id: str) -> dict[str, Any]:
        return dict(self._sessions[runtime_session_id]["login"])

    async def search_posts(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        keyword = str(payload.get("keyword") or "")
        return {
            "keyword": keyword,
            "items": [
                {
                    "result_index": 0,
                    "note_id": "65f0example",
                    "title": f"{keyword} 示例笔记",
                    "xsec_token": "mock_xsec_token",
                    "xsec_source": "pc_search",
                    "author": {"nickname": "demo"},
                }
            ],
            "cursor": "",
            "has_more": False,
        }

    async def open_note_from_search(self, runtime_session_id: str, search_item: dict[str, Any]) -> dict[str, Any]:
        return {"source": "search_ref", "note": {"note_id": search_item["note_id"], "title": search_item.get("title", "")}}

    async def open_note_by_xsec(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {"source": "xsec", "note": {"note_id": payload["note_id"], "title": "xsec note"}}

    async def fetch_root_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "comments": [{"comment_id": "c_demo", "content": "demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }

    async def fetch_sub_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return {
            "comments": [{"comment_id": "sc_demo", "content": "sub demo", "user": {}}],
            "cursor": "",
            "has_more": False,
        }

    @staticmethod
    def _qr_challenge(sequence: int) -> dict[str, Any]:
        issued = datetime.now(UTC).replace(microsecond=0)
        expires = issued + timedelta(minutes=2)
        return {
            "state": "waiting_qr_scan",
            "required_action": "scan_qr",
            "challenge": {
                "challenge_id": _id("qrch"),
                "type": "login_qr" if sequence == 1 else "security_qr",
                "sequence": sequence,
                "status": "pending",
                "image_base64": "iVBORw0KGgoAAAANSUhEUgAA...",
                "image_mime": "image/png",
                "issued_at": issued.isoformat().replace("+00:00", "Z"),
                "expires_at": expires.isoformat().replace("+00:00", "Z"),
            },
        }
