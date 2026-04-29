from __future__ import annotations

import os
from pathlib import Path

from interface_layer.runtime.base import RuntimeBackend
from interface_layer.runtime.mock import MockRuntime


def build_runtime() -> RuntimeBackend:
    mode = str(os.getenv("XHS_INTERFACE_RUNTIME", "original")).strip().lower() or "original"
    if mode in {"mock", "demo"}:
        return MockRuntime()
    if mode in {"original", "xhs_runtime"}:
        from interface_layer.runtime.xhs_runtime_adapter import XhsRuntimeAdapter

        parent_root = Path(os.getenv("XHS_INTERFACE_PARENT_ROOT", "..")).resolve()
        return XhsRuntimeAdapter(parent_root=parent_root)
    raise ValueError(f"unknown XHS_INTERFACE_RUNTIME: {mode}")
