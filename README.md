# 知舟 RAG

一个可直接运行的本地知识库问答工作台：Agno 负责 RAG、会话和模型编排，AG-UI 负责事件流协议，CopilotKit 提供流式聊天界面。

## 已实现

- 多文件上传：PDF、DOCX、Markdown、TXT、CSV、JSON、HTML
- 公共网页导入，并阻止本机／内网 URL
- 独立的 OpenAI 兼容主模型与 Embedding 服务
- 独立的 HTTP Reranker 服务，兼容常见 `results` / `data` 响应格式
- 三套独立模型名称、服务地址和 API Key，可在运行时热更新
- 基于资料作答、编号引用、资料不足提示
- SQLite 会话与知识条目持久化，LanceDB 本地向量持久化
- 知识库列表、原文件下载、删除、检索预览
- 独立模型配置页：主模型、Embedding、Reranker、召回参数和连接测试
- 响应式 CopilotKit 工作台和服务健康状态

## 架构

```text
浏览器
  ├─ /backend/* ───────────────► FastAPI 文档管理 API
  └─ /api/copilotkit ─► CopilotRuntime ─► /agui
                                              │
                         Agno Agent ◄─────────┘
                              │
              ┌───────────────┼────────────────┐
              ▼               ▼                ▼
       OpenAI-compatible  OpenAI-compatible  SQLite / LanceDB
         生成模型           Embedding         会话、条目、向量
                               │
                         HTTP Reranker
```

## 环境要求

- Python 3.12
- Node.js 20+
- `uv`
- PyPI 官方 Agno 2.9.0

Python 项目元数据位于 `backend/pyproject.toml`，Agno 直接从包索引安装。请进入 `backend/` 后执行 Python 与 `uv` 命令；`uv` 会自动使用同目录下的 `.venv`。

## 配置

如果 Key 已由 shell 导出，可以直接使用。也可以创建本地 `.env`：

```bash
cp .env.example .env
```

三个组件可以连接完全不同的提供商。下面保留当前 DeepSeek + 硅基流动组合作为默认示例：

```dotenv
MAIN_MODEL_ID=deepseek-v4-flash
MAIN_MODEL_BASE_URL=https://api.deepseek.com
MAIN_MODEL_API_KEY=...

EMBEDDING_MODEL_ID=BAAI/bge-m3
EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1/embeddings
EMBEDDING_API_KEY=...
EMBEDDING_DIMENSIONS=1024
EMBEDDING_SEND_DIMENSIONS=false

RERANKER_MODEL_ID=BAAI/bge-reranker-v2-m3
RERANKER_BASE_URL=https://api.siliconflow.cn/v1/rerank
RERANKER_API_KEY=...
```

`EMBEDDING_SEND_DIMENSIONS` 控制是否把 `dimensions` 放进 Embedding 请求。BAAI 等固定维度模型通常设为 `false`；支持可变输出维度的模型可设为 `true`。

主模型服务需要兼容 OpenAI Chat Completions。`EMBEDDING_BASE_URL` 和 `RERANKER_BASE_URL` 都填写完整请求地址，适配器不会自动追加路径；Embedding 服务需要兼容 OpenAI Embeddings，Reranker 使用 Bearer Token 发送 `model`、`query`、`documents`、`top_n` 和 `return_documents`，接受：

- 顶层 `results` 或 `data` 数组
- `index` 或 `document_index` 文档下标
- `relevance_score` 或 `score` 相关性分数

为平滑升级，旧的 `DEEPSEEK_*`、`SILICONFLOW_*`、`EMBEDDING_MODEL` 和 `RERANKER_MODEL` 环境变量与旧版 `runtime-config.json` 仍会自动迁移。旧版共享的硅基流动 Key 会分别成为 Embedding 和 Reranker 的初始 Key。

## 安装与启动

```bash
cd backend
uv sync

cd ../frontend
npm install
```

分别打开两个终端：

```bash
# 终端 1：FastAPI + Agno + AG-UI
cd backend
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 终端 2：CopilotKit + Next.js
cd frontend
npm run dev
```

打开 <http://localhost:3000>。后端 OpenAPI 位于 <http://127.0.0.1:8000/docs>。

在工作台左上角进入“模型配置”，或直接打开 <http://localhost:3000/settings>。页面可以修改：

- 主模型名称、OpenAI 兼容服务地址和独立 API Key
- Embedding 模型名称、向量维度、OpenAI 兼容服务地址和独立 API Key
- Reranker 模型名称、独立 BASE URL、独立 API Key、召回与分块参数
- 三个模型组件各自的最小连接测试

保存后配置会立即应用到后续请求，并持久化在本机 `data/runtime-config.json`。该文件权限会设置为 `0600`；页面只返回凭据是否已配置，不会把 API Key 回传给浏览器。环境变量中的 Key 只有在页面输入替换值时才会写入该文件。

已有资料时，Embedding 模型、服务地址和向量维度会锁定，避免同一向量表混入不兼容的向量；删除全部资料后即可修改。Embedding Key、主模型、Reranker 和检索参数不受此限制。

## 验证

```bash
cd backend
uv run ruff check .
uv run pytest

cd ../frontend
npm run lint
npm run build
```

## 主要接口

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `POST` | `/agui` | AG-UI 流式 Agent 入口 |
| `GET` | `/api/health` | 模型与向量库状态 |
| `GET` / `PUT` | `/api/settings` | 读取或更新运行配置 |
| `POST` | `/api/settings/test/{component}` | 测试主模型、Embedding 或 Reranker |
| `GET` | `/api/documents` | 列出知识库资料 |
| `POST` | `/api/documents` | 上传一个或多个文件 |
| `POST` | `/api/documents/url` | 导入公共网页 |
| `DELETE` | `/api/documents/{id}` | 删除资料及其向量 |
| `POST` | `/api/search` | 查看检索和重排结果 |

数据默认保存在 `data/`，该目录已加入 `.gitignore`。删除知识条目时会同时删除对应向量和本地原文件。
