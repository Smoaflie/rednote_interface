from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from interface_layer.runtime.base import RuntimeBackendError


def _env_flag(name: str, default: bool = False) -> bool:
    raw = str(os.getenv(name, "")).strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


@dataclass
class BrowserProfile:
    launcher: Any
    cdp_url: str

    async def close(self) -> None:
        await asyncio.to_thread(self.launcher.cleanup)


async def launch_browser_profile(user_data_dir: str) -> BrowserProfile:
    return await asyncio.to_thread(_launch_browser_profile_sync, user_data_dir)


def _launch_browser_profile_sync(user_data_dir: str) -> BrowserProfile:
    if not str(user_data_dir or "").strip():
        raise RuntimeBackendError("missing_params", "user_data_dir is required")
    try:
        from tools.browser_launcher import BrowserLauncher
    except Exception as exc:
        raise RuntimeBackendError("backend_unavailable", "browser launcher import failed", {"error": str(exc)}) from exc

    launcher = BrowserLauncher()
    browser_paths = launcher.detect_browser_paths()
    if not browser_paths:
        raise RuntimeBackendError("backend_unavailable", "no Chrome or Edge browser executable was found")

    profile_dir = Path(user_data_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    debug_port = launcher.find_available_port(int(os.getenv("XHS_INTERFACE_BROWSER_PORT", "9222") or "9222"))
    launcher.launch_browser(
        browser_paths[0],
        debug_port,
        headless=_env_flag("XHS_INTERFACE_BROWSER_HEADLESS", False),
        user_data_dir=str(profile_dir),
    )
    timeout = int(os.getenv("XHS_INTERFACE_BROWSER_READY_TIMEOUT", "30") or "30")
    if not launcher.wait_for_browser_ready(debug_port, timeout=timeout):
        launcher.cleanup()
        raise RuntimeBackendError(
            "backend_unavailable",
            f"browser did not expose CDP within {timeout}s",
            {"debug_port": debug_port, "user_data_dir": str(profile_dir)},
        )
    return BrowserProfile(launcher=launcher, cdp_url=f"http://127.0.0.1:{debug_port}")
