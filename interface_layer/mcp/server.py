from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from interface_layer.services.session_store import SessionStore

from .prompts import register_prompts
from .resources import register_resources
from .tools import register_tools


def create_mcp_server(store: SessionStore) -> FastMCP:
    mcp = FastMCP(
        "XHS Interface Layer",
        instructions=(
            "Use session-bound XHS tools in strict order: create, bind, login, "
            "search, open note, then fetch comments. Handles are short-lived "
            "and must match the current session context."
        ),
        streamable_http_path="/",
        stateless_http=False,
        json_response=True,
    )
    register_tools(mcp, store)
    register_resources(mcp, store)
    register_prompts(mcp)
    return mcp
