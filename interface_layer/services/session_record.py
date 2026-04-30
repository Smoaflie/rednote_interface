from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass
class SessionRecord:
    session_id: str
    purpose: str | None
    user_data_dir: str
    runtime_options: dict[str, Any] = field(default_factory=dict)
    runtime_session_id: str = ""
    status: str = "created"
    bound: bool = False
    token: str | None = None
    login: dict[str, Any] = field(default_factory=lambda: {"state": "not_started", "required_action": "none"})
    current_context: dict[str, Any] = field(default_factory=dict)
    search_refs: dict[str, dict[str, Any]] = field(default_factory=dict)
    root_comment_handles: dict[str, dict[str, Any]] = field(default_factory=dict)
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

    def persistent_state(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "purpose": self.purpose,
            "user_data_dir": self.user_data_dir,
            "runtime_options": self.runtime_options,
            "status": self.status,
            "bound": self.bound,
            "login": self.login,
            "current_context": self.current_context,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_persistent(cls, payload: dict[str, Any]) -> "SessionRecord":
        status = str(payload.get("status") or "created")
        if bool(payload.get("bound")) or status == "bound":
            status = "idle"
        return cls(
            session_id=str(payload["session_id"]),
            purpose=payload.get("purpose"),
            user_data_dir=str(payload["user_data_dir"]),
            runtime_options=dict(payload.get("runtime_options") or {}),
            status=status,
            bound=False,
            token=None,
            runtime_session_id="",
            login={"state": "not_started", "required_action": "none"},
            current_context={},
            created_at=str(payload.get("created_at") or _now()),
            updated_at=str(payload.get("updated_at") or _now()),
        )
