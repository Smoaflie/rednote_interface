# 小红书接口层

小红书接口层是从现有采集项目中抽离出来的 Python 服务项目。当前阶段先沉淀
API 契约与文档预览，后续会在本目录下实现正式接口层服务器。

## 当前内容

- `api-docs/`：接口定义、双语 OpenAPI 生成、接口文档预览。

## 预留目录

后续 Python 服务实现会放在独立源码目录中，例如：

```text
interface-layer/
├── api-docs/              # 接口定义与预览工具包
├── docs/                  # 操作指南、部署说明、接入案例、排障文档
├── src/ 或 interface_layer/ # Python 服务实现
├── tests/                 # Python 测试
└── README.md
```

`docs/` 不承载 OpenAPI 契约源。它会留给实际使用者阅读的操作文档、部署文档和应用案例。

## API 文档预览

进入 `api-docs/`：

```powershell
cd interface-layer\api-docs
npm install
npm run build:i18n
npm run preview
```

打开：

```text
http://127.0.0.1:8088/site/
```

默认展示中文界面，右上角可切换 English。

## 接口服务器

当前服务实现使用 FastAPI，应用入口为：

```text
interface_layer.app:create_app
```

本地启动：

```powershell
uvicorn interface_layer.app:create_app --factory --host 127.0.0.1 --port 8000
```

服务启动后会同时暴露两套入口：

- REST API：`/v1/*`、`/admin/v1/*`
- MCP Streamable HTTP：`/mcp`

Session 状态通过文件系统持久化，默认写入：

```text
browser_data/sessions/<session_id>/session.json
```

每个 session 同时会分配默认浏览器 profile 目录：

```text
browser_data/sessions/<session_id>/profile/
```

服务重启后，接口层会重新加载已有 session，因此 `GET /v1/sessions` 仍能看到历史
session。出于占用安全考虑，重启恢复的 session 会统一变成 `idle`，不会保留旧 token
或运行时句柄；应用层需要重新 bind。runtime 是 session 内部的临时执行对象，不单独持久化。
登录状态、搜索引用、当前帖子上下文和评论句柄都由 runtime 维护，程序重启后会重置；
接口层会用 `session.json` 和对应 `profile/` 重新创建 runtime，并在需要时重新验证
profile 是否仍可登录。

`bind` 只声明当前调用方的独占占用并返回 token，不会接收 runtime/profile 参数。Cookie
只在 `POST /v1/sessions/{session_id}/login` 且 `action` 为 `cookie` 时传入，并注入
该 session 的浏览器 profile。

不设置 `XHS_INTERFACE_RUNTIME` 时默认使用 `original`，也就是正常工作模式。只有在做契约测试或演示假数据时，才显式切到 mock：

```powershell
$env:XHS_INTERFACE_RUNTIME="mock"
uvicorn interface_layer.app:create_app --factory --host 127.0.0.1 --port 8000
```

## MCP 接入

MCP 入口复用接口层现有 session/token 模型。普通工具需要先创建并绑定 session，随后用
返回的 token 登录、搜索、打开帖子和读取评论。管理工具需要额外传入 `admin_token`。

主要 tools：

- `xhs_session_list`
- `xhs_session_create`
- `xhs_session_bind`
- `xhs_session_unbind`
- `xhs_login_run_action`
- `xhs_login_get_status`
- `xhs_search_posts`
- `xhs_note_open_from_search`
- `xhs_note_open_by_xsec`
- `xhs_comment_fetch_root`
- `xhs_comment_fetch_sub`
- `xhs_diagnostics_get`
- `xhs_admin_force_unbind`
- `xhs_admin_destroy_session`

只读 resources：

- `xhs://sessions`
- `xhs://session/{session_id}/state`
- `xhs://session/{session_id}/diagnostics`

工作流 prompts：

- `xhs_cookie_login_workflow`
- `xhs_search_open_comment_workflow`
- `xhs_recover_from_context_error`

Python MCP client 最小示例：

```python
import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def main():
    async with streamablehttp_client("http://127.0.0.1:8000/mcp/") as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print([tool.name for tool in tools.tools])

            created = await session.call_tool("xhs_session_create", {"purpose": "mcp-demo"})
            print(created.structuredContent)


anyio.run(main)
```

MCP tool 返回结构和 REST 响应保持一致：

```json
{
  "ok": true,
  "data": {},
  "meta": {
    "request_id": "req_xxx",
    "operation": "xhs_session_create",
    "retry_count": 0,
    "warnings": []
  }
}
```

## 维护原则

- Python 服务项目根目录不放 `package.json`。
- Node/npm 只存在于 `api-docs/`，作为接口文档预览工具链。
- OpenAPI 结构源、翻译源、生成产物都收束在 `api-docs/openapi/`。
- `api-docs/openapi/dist/*.yaml` 是生成产物，不要手动编辑。

## 许可证

本项目使用 MIT 许可证。详情见 [LICENSE](LICENSE)。
