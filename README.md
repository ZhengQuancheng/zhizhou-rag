# 知舟 RAG

一个可直接运行的本地知识库问答工作台：Agno 负责 RAG、会话和模型编排，AG-UI 负责事件流协议，CopilotKit v2 负责前端与智能体的连接。界面为自建的三栏工作台，没有任何悬浮聊天窗。

## 已实现

- **多知识库**：可建立任意多个知识库，资料、向量、原文件、对话彼此完全隔离
- **每库多轮对话**：每个知识库拥有独立的对话列表，可新建、重命名、删除，历史持久化后可随时切回
- **级联清除**：删除知识库会一并清除它的向量库、原文件、内容索引、全部对话和 Agno 会话
- **删除资料即删向量**：移除单份资料时同步删除其在 LanceDB 中的全部分块和本地原文件
- 多文件上传：PDF、DOCX、Markdown、TXT、CSV、JSON、HTML
- 公共网页导入，并阻止本机／内网 URL；上传与删除完成后资料面板自动刷新
- 建索引在工作线程中进行，索引大文件时接口依然可用，不会整站卡死
- 工具式 RAG：智能体按当前对话解析所属知识库后调用检索工具，只在该库范围内作答
- 基于资料作答、编号引用、资料不足提示、Markdown 与表格渲染
- 独立的 OpenAI 兼容主模型与 Embedding 服务
- 独立的 HTTP Reranker 服务，兼容常见 `results` / `data` 响应格式
- 三套独立模型名称、服务地址和 API Key，可在运行时热更新
- 独立模型配置页：主模型、Embedding、Reranker、召回参数和连接测试
- 响应式三栏工作台（知识库侧栏 / 对话区 / 资料面板）和服务健康状态

## 架构

```text
浏览器（自建三栏工作台，无悬浮窗）
  ├─ /backend/* ───────────────► FastAPI 知识库 / 对话 / 文档 API
  └─ /api/copilotkit ─► CopilotRuntime v2 ─► /agui
                                                 │
                            Agno Agent ◄─────────┘
                                 │ threadId = 对话 ID → 解析所属知识库
                                 ▼
                          search_knowledge_base
              ┌──────────────────┼────────────────────┐
              ▼                  ▼                    ▼
       OpenAI-compatible  OpenAI-compatible   每个知识库独立的
         生成模型            Embedding        LanceDB + contents.db
                                 │
                           HTTP Reranker
```

## 数据布局

每个知识库是 `data/knowledge-bases/` 下的一个独立目录，删除知识库等价于删除该目录：

```text
data/
├─ rag.db                          # Agno 会话
├─ runtime-config.json             # 运行时模型配置（0600）
└─ knowledge-bases/
   └─ <知识库 ID>/
      ├─ knowledge-base.json       # 名称、描述、时间戳
      ├─ contents.db               # 该库的资料索引
      ├─ lancedb/                  # 该库的向量表
      ├─ uploads/                  # 该库的原文件
      └─ conversations/            # 该库的多轮对话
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

任意知识库中还有资料时，Embedding 模型、服务地址和向量维度会锁定，避免向量表混入不兼容的向量；清空所有知识库的资料后即可修改。Embedding Key、主模型、Reranker 和检索参数不受此限制。

## 使用流程

1. 左栏“新建知识库”，为一批资料建立独立空间；首次打开会自动创建“我的知识库”。
2. 右栏拖入文件或导入网页，资料只进入当前选中的知识库。
3. 中间提问。智能体先检索当前知识库，再按编号引用作答，并在末尾列出参考来源。
4. 同一个知识库下可以用左栏的“新建对话”开多轮独立会话，切换知识库会自动切到它自己的对话列表。

## 资料导入限制

单份资料除了受 `MAX_UPLOAD_MB`（默认 15 MB）限制，还受 `MAX_DOCUMENT_CHUNKS`（默认 1200）限制。字节数并不能反映建索引的代价：一个 14 MB 的纯文本会切成上万个分块，需要上万次 Embedding 请求，可能耗时数小时。超限时接口会立即返回 413 并说明预计分块数，请把资料拆分后分批导入。

导入网页时会解析域名并拒绝回环、链路本地（含 `169.254.169.254` 云元数据）、RFC1918 内网、ULA 与 CGNAT 地址。这里不使用 Python 的 `ip.is_global`：它同时会拒绝 `198.18.0.0/15`，而 Clash、sing-box 等透明代理正是用这个网段做 fake-IP DNS 应答。若按 `is_global` 判断，在这类代理环境下每一个公网域名都会被误判为内网地址。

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
| `GET` / `POST` | `/api/knowledge-bases` | 列出或新建知识库 |
| `GET` / `PUT` | `/api/knowledge-bases/{kb}` | 读取或重命名知识库 |
| `DELETE` | `/api/knowledge-bases/{kb}` | 删除知识库及其全部数据 |
| `GET` | `/api/knowledge-bases/{kb}/documents` | 列出该库资料 |
| `POST` | `/api/knowledge-bases/{kb}/documents` | 上传一个或多个文件 |
| `POST` | `/api/knowledge-bases/{kb}/documents/url` | 导入公共网页 |
| `DELETE` | `/api/knowledge-bases/{kb}/documents/{id}` | 删除资料及其向量 |
| `GET` | `/api/knowledge-bases/{kb}/documents/{id}/download` | 下载本地原文件 |
| `POST` | `/api/knowledge-bases/{kb}/search` | 查看检索和重排结果 |
| `GET` / `POST` | `/api/knowledge-bases/{kb}/conversations` | 列出或新建对话 |
| `GET` / `PUT` / `DELETE` | `/api/knowledge-bases/{kb}/conversations/{id}` | 读取、更新或删除对话 |

数据默认保存在 `data/`，该目录已加入 `.gitignore`。

- 删除一份资料：同时删除它在该库 LanceDB 中的全部向量分块、内容索引记录和本地原文件。
- 删除一个知识库：整个知识库目录（向量、原文件、内容索引、对话）连同对应的 Agno 会话一并清除，其他知识库不受影响。
