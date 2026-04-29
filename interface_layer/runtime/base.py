from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class RuntimeBackendError(Exception):
    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)


class RuntimeBackend(Protocol):
    async def create_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def close_session(self, runtime_session_id: str) -> None:
        raise NotImplementedError

    async def run_login_action(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def get_login_status(self, runtime_session_id: str) -> dict[str, Any]:
        raise NotImplementedError

    async def search_posts(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def open_note_from_search(self, runtime_session_id: str, search_item: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def open_note_by_xsec(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def fetch_root_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    async def fetch_sub_comments(self, runtime_session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
