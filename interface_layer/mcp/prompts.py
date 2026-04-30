from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register_prompts(mcp: FastMCP) -> None:
    @mcp.prompt(name="xhs_cookie_login_workflow")
    def cookie_login_workflow() -> str:
        return (
            "Create a session, bind it, then call xhs_login_run_action with "
            "action='cookie' and a browser cookie containing a1 and web_session. "
            "Use xhs_login_get_status to inspect the state. Continue only when "
            "state is ready."
        )

    @mcp.prompt(name="xhs_search_open_comment_workflow")
    def search_open_comment_workflow() -> str:
        return (
            "After login is ready, call xhs_search_posts. Open a result with "
            "xhs_note_open_from_search using the returned search_ref_id. Fetch "
            "root comments only after a note_handle is returned. Fetch sub "
            "comments only with root_comment_handle values returned by the root "
            "comment tool."
        )

    @mcp.prompt(name="xhs_recover_from_context_error")
    def recover_from_context_error() -> str:
        return (
            "For stale_context, repeat the search and use a fresh search_ref_id. "
            "For invalid_context while fetching comments, reopen the note and "
            "fetch root comments again before requesting sub comments. Do not "
            "reuse old handles across a new session position."
        )
