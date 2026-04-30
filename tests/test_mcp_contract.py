import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from fastapi.testclient import TestClient

from interface_layer.app import create_app
from interface_layer.mcp import create_mcp_server
from interface_layer.runtime.mock import MockRuntime
from interface_layer.services.session_store import SessionStore


def _structured(result: Any) -> dict[str, Any]:
    if isinstance(result, tuple) and len(result) == 2:
        return dict(result[1])
    if isinstance(result, dict):
        return result
    raise AssertionError(f"unexpected MCP result: {result!r}")


class McpContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.store = SessionStore(MockRuntime(), profile_root=Path(self.temp_dir.name))
        self.mcp = create_mcp_server(self.store)

    async def asyncTearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_tools_are_discoverable(self) -> None:
        tools = await self.mcp.list_tools()
        names = {tool.name for tool in tools}

        self.assertIn("xhs_session_create", names)
        self.assertIn("xhs_search_posts", names)
        self.assertIn("xhs_admin_destroy_session", names)

    async def test_mcp_linear_note_and_comment_flow(self) -> None:
        created = _structured(await self.mcp.call_tool("xhs_session_create", {"purpose": "mcp-test"}))
        self.assertTrue(created["ok"])
        session_id = created["data"]["session_id"]

        bound = _structured(await self.mcp.call_tool("xhs_session_bind", {"session_id": session_id}))
        token = bound["data"]["token"]

        login = _structured(
            await self.mcp.call_tool(
                "xhs_login_run_action",
                {"session_id": session_id, "token": token, "action": "cookie", "cookie": "a1=x; web_session=y"},
            )
        )
        self.assertEqual(login["data"]["state"], "ready")

        search = _structured(
            await self.mcp.call_tool(
                "xhs_search_posts",
                {"session_id": session_id, "token": token, "keyword": "露营装备", "limit": 5},
            )
        )
        search_ref_id = search["data"]["items"][0]["search_ref_id"]

        opened = _structured(
            await self.mcp.call_tool(
                "xhs_note_open_from_search",
                {"session_id": session_id, "token": token, "search_ref_id": search_ref_id},
            )
        )
        note_handle = opened["data"]["note_handle"]

        roots = _structured(
            await self.mcp.call_tool(
                "xhs_comment_fetch_root",
                {"session_id": session_id, "token": token, "note_handle": note_handle, "limit": 2},
            )
        )
        root_handle = roots["data"]["comments"][0]["root_comment_handle"]

        sub = _structured(
            await self.mcp.call_tool(
                "xhs_comment_fetch_sub",
                {"session_id": session_id, "token": token, "root_comment_handle": root_handle, "limit": 2},
            )
        )
        self.assertEqual(sub["data"]["comments"][0]["comment_id"], "sc_demo")

    async def test_mcp_errors_use_interface_envelope(self) -> None:
        created = _structured(await self.mcp.call_tool("xhs_session_create", {"purpose": "mcp-error"}))
        session_id = created["data"]["session_id"]
        bound = _structured(await self.mcp.call_tool("xhs_session_bind", {"session_id": session_id}))

        stale = _structured(
            await self.mcp.call_tool(
                "xhs_note_open_from_search",
                {"session_id": session_id, "token": bound["data"]["token"], "search_ref_id": "sref_missing"},
            )
        )

        self.assertFalse(stale["ok"])
        self.assertEqual(stale["error"]["code"], "stale_context")
        self.assertEqual(stale["meta"]["session_id"], session_id)

    async def test_resources_and_prompts_are_discoverable(self) -> None:
        resources = await self.mcp.list_resources()
        resource_uris = {str(item.uri) for item in resources}
        self.assertIn("xhs://sessions", resource_uris)

        prompts = await self.mcp.list_prompts()
        prompt_names = {prompt.name for prompt in prompts}
        self.assertIn("xhs_cookie_login_workflow", prompt_names)
        self.assertIn("xhs_search_open_comment_workflow", prompt_names)

        contents = await self.mcp.read_resource("xhs://sessions")
        payload = json.loads(contents[0].content)
        self.assertTrue(payload["ok"])


class McpMountTests(unittest.TestCase):
    def test_fastapi_app_mounts_mcp_endpoint(self) -> None:
        with TemporaryDirectory() as temp_dir:
            app = create_app(runtime=MockRuntime(), profile_root=Path(temp_dir))

            self.assertTrue(hasattr(app.state, "mcp_server"))
            self.assertIn("/mcp", {getattr(route, "path", "") for route in app.routes})

    def test_streamable_http_endpoint_initializes(self) -> None:
        with TemporaryDirectory() as temp_dir:
            app = create_app(runtime=MockRuntime(), profile_root=Path(temp_dir))
            with TestClient(app, base_url="http://127.0.0.1:8000") as client:
                response = client.post(
                    "/mcp/",
                    headers={
                        "Accept": "application/json, text/event-stream",
                        "Content-Type": "application/json",
                    },
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2025-06-18",
                            "capabilities": {},
                            "clientInfo": {"name": "contract", "version": "0.1.0"},
                        },
                    },
                )

        self.assertEqual(response.status_code, 200)
        self.assertIn("mcp-session-id", response.headers)
        self.assertEqual(response.json()["result"]["serverInfo"]["name"], "XHS Interface Layer")


if __name__ == "__main__":
    unittest.main()
