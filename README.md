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

不设置 `XHS_INTERFACE_RUNTIME` 时默认使用 `original`，也就是正常工作模式。只有在做契约测试或演示假数据时，才显式切到 mock：

```powershell
$env:XHS_INTERFACE_RUNTIME="mock"
uvicorn interface_layer.app:create_app --factory --host 127.0.0.1 --port 8000
```

运行测试：

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

## 维护原则

- Python 服务项目根目录不放 `package.json`。
- Node/npm 只存在于 `api-docs/`，作为接口文档预览工具链。
- OpenAPI 结构源、翻译源、生成产物都收束在 `api-docs/openapi/`。
- `api-docs/openapi/dist/*.yaml` 是生成产物，不要手动编辑。

## 许可证

本项目使用 MIT 许可证。详情见 [LICENSE](LICENSE)。
