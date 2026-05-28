# Bot Backend

基于 **Flask** 与 **LangChain Agent** 的对话后端服务。通过 [OpenRouter](https://openrouter.ai/) 调用大模型，并集成时间查询与网页搜索工具；支持多轮会话（按 `session_id` 区分线程）与流式输出。

## 功能概览

| 能力 | 说明 |
|------|------|
| 多轮对话 | 使用 LangGraph `checkpointer`，同一 `session_id` 共享上下文 |
| 会话持久化 | 默认写入 `data/langgraph_checkpoints.sqlite`（需安装 `langgraph-checkpoint-sqlite`）；未安装时退化为内存存储 |
| 工具调用 | Agent 可自动调用下方五个工具 |
| 服务端时间 | 每条用户消息会附带 `[Server time: ...]`，避免模型被历史日期误导 |
| 流式回复 | `/chat/stream` 以 SSE 逐段返回生成内容 |

### Agent 工具

| 工具 | 作用 |
|------|------|
| `get_current_time` | 返回服务器本地当前时间 |
| `get_time_by_location` | 按 IANA 时区（如 `Asia/Shanghai`）返回当地时间 |
| `web_search` | 通过 DuckDuckGo 搜索网络信息（需 `ddgs` 或 `duckduckgo-search`） |
| `fetch_page` | 用 Playwright 无头浏览器按 URL 抓取可见正文（支持 JS 渲染；默认约 12000 字符） |
| `wikidata_lookup` | 查询 Wikidata 结构化知识（人名/作品名或 Q-id；无需额外 pip 包） |

## 环境要求

- Python 3.10+
- 环境变量（项目根目录 `.env`）：

```env
OPENROUTER_API_KEY=你的_OpenRouter_API_Key
```

### 主要依赖（示例安装）

```bash
pip install flask python-dotenv langchain langchain-openai langgraph
pip install langgraph-checkpoint-sqlite   # 推荐：会话落盘
pip install ddgs                          # 或 duckduckgo-search，用于 web_search
pip install playwright
playwright install chromium               # fetch_page 无头浏览器
```

## 启动服务

```bash
python src/main.py
```

默认监听 `http://0.0.0.0:12000`。

## HTTP 接口

### `GET /`

健康检查 / 占位接口。

**响应示例：**

```json
{"message": "Hello, World!"}
```

---

### `POST /chat`

同步对话：等待 Agent 完整推理后一次性返回。

**请求体（JSON）：**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `message` | string | 是 | 用户输入，非空 |
| `session_id` | string | 否 | 会话线程 ID，默认 `default` |

**请求示例：**

```json
{
  "session_id": "user-001",
  "message": "北京现在几点？"
}
```

**成功响应（200）：**

```json
{
  "session_id": "user-001",
  "response": "..."
}
```

`response` 为模型最终回复（可能是字符串或内容块列表，取决于模型返回格式）。

**错误：**

| 状态码 | 说明 |
|--------|------|
| 400 | 请求体不是 JSON、或缺少/空的 `message` |
| 502 | Agent 调用异常 |

---

### `POST /chat/stream`

流式对话：使用 **Server-Sent Events (SSE)** 推送增量文本。

**请求体：** 与 `POST /chat` 相同。

**响应：** `Content-Type: text/event-stream`，每行格式为 `data: {json}\n\n`。

**事件类型：**

| `type` | 字段 | 说明 |
|--------|------|------|
| `status` | `message` | Stage hints (e.g. \"Model is thinking…\") |
| `tool_start` | `name`, `args`, `label` | 开始调用某工具 |
| `tool_done` | `name`, `label` | 工具执行完成 |
| `delta` | `text` | 助手回复的一段文本增量 |
| `done` | `session_id` | 流结束 |
| `error` | `message` | 流式过程中失败 |

**客户端示例：** 见 `test/send_request.py`。

```bash
python test/send_request.py
```

## 项目结构

```
bot_backend/
├── src/
│   ├── main.py          # Flask 入口与 HTTP 路由
│   ├── agent.py         # 本地调试脚本（非 Web 服务）
│   └── tools/
│       ├── time.py       # 时间相关工具
│       ├── search.py     # DuckDuckGo 搜索工具
│       ├── fetch_page.py # Playwright 按 URL 抓取网页正文
│       └── wikidata.py   # Wikidata 结构化查询
├── data/                # 运行时生成：SQLite checkpoint 数据库
├── utils/
│   ├── check_db.py      # 只读查看会话 checkpoint
│   └── delete_thread.py # 删除指定 thread 的全部 checkpoint
├── test/
│   └── send_request.py  # 流式接口调用示例
└── api_test.py          # OpenRouter 直连测试（与主服务无关）
```

## 运维工具

### 查看会话记录

```bash
python utils/check_db.py                    # 列出所有 thread_id
python utils/check_db.py -t <session_id>  # 查看最新 checkpoint 消息
python utils/check_db.py -t <session_id> --history --limit 20
```

### 删除某会话的全部历史

```bash
python utils/delete_thread.py -t <session_id> --yes
```

## 配置说明

- **模型：** `openrouter/free`（`src/main.py` 中 `ChatOpenAI` 配置）
- **API 基址：** `https://openrouter.ai/api/v1`
- **Checkpoint 路径：** `data/langgraph_checkpoints.sqlite`
- **请求日志：** 每次请求会在控制台打印方法、路径与 `session_id`

## 注意事项

- 请勿将 `.env` 或真实 API Key 提交到版本库。
- `src/agent.py` 含调试断点（`ipdb`），仅用于本地开发，生产请使用 `src/main.py`。
- 未安装 `langgraph-checkpoint-sqlite` 时，服务重启后会话上下文会丢失。
