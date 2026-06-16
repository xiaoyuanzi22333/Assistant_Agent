# Bot Backend

基于 **Flask** 与 **LangChain Agent** 的文学数据对话后端。通过 [OpenRouter](https://openrouter.ai/) 调用大模型，集成时间查询、网页搜索、Wikidata 查询、页面抓取等工具；支持多轮会话、流式输出、多模型切换，以及按用户隔离的会话历史管理。

典型使用场景：前端（如 Vite 聊天界面）发送用户问题 → 后端 Agent 自动决定是否调用工具 → 流式返回回答；同一用户的多轮对话通过 `session_id` 保持上下文；管理员可切换更强模型。

## 功能概览

| 能力 | 说明 | 实际效果 |
|------|------|----------|
| 多轮对话 | LangGraph `checkpointer` 按 `session_id` 存取消息 | 同一 `session_id` 下，模型能记住前几轮内容 |
| 会话持久化 | 默认写入 `data/langgraph_checkpoints.sqlite` | 服务重启后历史不丢（需安装 `langgraph-checkpoint-sqlite`） |
| 多模型 | Free / Premium 分级，请求体可选模型 | 普通用户用免费模型；admin 可切 DeepSeek、Qwen、Llama 等 |
| 会话管理 | HTTP API 列出 / 查看 / 删除历史 | 前端侧边栏展示聊天列表，用户只能操作自己的会话 |
| 工具调用 | Agent 按需调用五个工具 | 查时间、搜网页、读页面、查 Wikidata，回答有据可查 |
| 服务端时间 | 每条用户消息附带 `[Server time: ...]` | 避免模型把聊天记录里的旧日期当成「今天」 |
| 流式回复 | `/chat/stream` 以 SSE 推送 | 前端逐字显示，并展示「正在搜索…」等工具状态 |
| CORS | 响应头允许跨域 | Vite 开发服务器（如 `:5173`）可直接调用 `:12000` 的后端 |

### Agent 定位与工具策略

系统提示词将 Agent 定义为**文学数据助手**，工具使用优先级大致为：

1. **`wikidata_lookup`** — 人物、作品、地点、奖项等结构化事实，优先于网页搜索
2. **`web_search`** — 需要最新或外部信息时使用，须引用工具结果，不可编造来源
3. **`fetch_page`** — 搜索摘要不够时，按 URL 抓取完整正文
4. **`get_current_time` / `get_time_by_location`** — 时间相关问题

### Agent 工具

| 工具 | 作用 | 触发示例 |
|------|------|----------|
| `get_current_time` | 返回服务器本地当前时间 | 「现在几点？」 |
| `get_time_by_location` | 按 IANA 时区返回当地时间 | 「东京现在几点？」（传 `Asia/Tokyo`） |
| `web_search` | DuckDuckGo 搜索（需 `ddgs` 或 `duckduckgo-search`） | 「本周有什么文学新闻？」 |
| `fetch_page` | Playwright 无头浏览器抓取页面正文（支持 JS；默认约 12000 字符） | 「这个链接里写了什么？」 |
| `wikidata_lookup` | 查询 Wikidata（人名/作品名或 Q-id；无需额外 pip 包） | 「曹雪芹的国籍和职业是什么？」 |

## 环境要求

- Python 3.10+
- 环境变量（项目根目录 `.env`）：

```env
OPENROUTER_API_KEY=你的_OpenRouter_API_Key

# 可选：admin 权限校验用的用户数据库
# 默认指向前端项目 usr_system/auth.sqlite3（与 vite-project 同级目录）
# AUTH_DB_PATH=/path/to/auth.sqlite3
```

| 变量 | 必填 | 说明 |
|------|------|------|
| `OPENROUTER_API_KEY` | 是 | OpenRouter API 密钥，所有模型调用均经此网关 |
| `AUTH_DB_PATH` | 否 | 用户认证 SQLite 路径；用于判断 `is_admin`，从而开放 Premium 模型 |

### 主要依赖

```bash
pip install flask python-dotenv langchain langchain-openai langgraph
pip install langgraph-checkpoint-sqlite   # 推荐：会话落盘
pip install ddgs                          # 或 duckduckgo-search，用于 web_search
pip install playwright
playwright install chromium               # fetch_page 无头浏览器
```

未安装 `langgraph-checkpoint-sqlite` 时，服务启动会打印警告并退化为 `InMemorySaver`：**重启后会话全部丢失**。

## 启动服务

```bash
python src/main.py
```

默认监听 `http://0.0.0.0:12000`。每次请求会在控制台打印方法、路径与 `session_id`，便于排查。

## 模型与权限

### 可用模型

| `model` 键 | 显示名 | OpenRouter ID | 权限 |
|-----------|--------|---------------|------|
| `free`（默认） | Free | `openrouter/free` | 所有人 |
| `deepseekv4` | DeepSeek V4 | `deepseek/deepseek-v4-flash` | 仅 admin |
| `qwen25` | Qwen 2.5 | `qwen/qwen-2.5-72b-instruct` | 仅 admin |
| `llama31` | Meta Llama 3.1 | `meta-llama/llama-3.1-70b-instruct` | 仅 admin |

### 如何选择与校验

- 在 `POST /chat` 或 `POST /chat/stream` 请求体中传 `"model": "deepseekv4"` 即可切换；`"model": "default"` 等价于 `free`
- 传未知模型键时，自动回退到 `free`
- 每个模型对应一个独立 Agent 实例（懒加载缓存），切换模型不影响其他模型的 checkpoint

### Admin 判定流程

1. 从 `session_id` 解析 username：格式须为 `{username}_{后缀}`，取下划线前的部分  
   例：`alice_2026-06-10T12-30-45-123Z` → username 为 `alice`
2. 若 `session_id` 为 `default` 或无下划线前缀，则无法解析 username，**不能使用 Premium 模型**
3. 连接 `AUTH_DB_PATH` 数据库，查 `users` 表中该 username 的 `is_admin` 字段
4. `is_admin = 1` → 允许 Premium；否则请求 Premium 模型返回 **403**

```json
{"error": "Premium models require admin access."}
```

### 前端配合方式

- 登录后，`GET /chat/models?username=alice` 返回 alice 可用的模型列表（admin 会看到全部四个，普通用户只看到 `free`）
- 聊天请求带上与登录用户一致的 `session_id` 前缀，才能使用 Premium 模型

## 会话 ID 约定

前端建议采用 **`{username}_{ISO时间戳}`** 格式创建新会话：

```
alice_2026-06-10T12-30-45-123Z
```

其中时间戳里的 `:` 替换为 `-`，便于作为 URL 路径段。

| 约定 | 作用 |
|------|------|
| `{username}_` 前缀 | 会话历史 API 据此校验归属，用户 A 无法读取/删除用户 B 的会话 |
| 嵌入的时间戳 | `GET /chat/sessions` 返回的 `created_at` 从 ID 中解析，无需额外字段 |
| 同一 ID 多次请求 | LangGraph 在同一 `thread_id` 上追加消息，实现多轮对话 |

**注意：** 若 `session_id` 不符合 `{username}_` 格式（如直接用 `"default"`），对话仍可正常进行，但不会被会话列表 API 收录，也无法通过 HTTP API 按用户删除。

## HTTP 接口

所有 `/chat/*` 路由均支持 CORS 预检（`OPTIONS`），允许 `Content-Type`、`Accept` 头。

### `GET /`

健康检查。

```json
{"message": "Hello, World!"}
```

---

### `GET /chat/models`

列出当前用户可用的模型。

**Query 参数：**

| 参数 | 必填 | 说明 |
|------|------|------|
| `username` | 否 | 传入则按 admin 状态过滤 Premium 模型 |

**响应示例（普通用户）：**

```json
{
  "models": [
    {"id": "free", "label": "Free", "tier": "free", "default": true}
  ],
  "default": "free"
}
```

**响应示例（admin 用户）：** 额外包含 `deepseekv4`、`qwen25`、`llama31`，每个带 `"tier": "premium"`。

---

### `POST /chat`

同步对话：等待 Agent 完整推理（含工具调用）后一次性返回。

**请求体（JSON）：**

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `message` | string | 是 | 用户输入，非空 |
| `session_id` | string | 否 | 会话线程 ID，默认 `default` |
| `model` | string | 否 | 模型键，默认 `free` |

**请求示例：**

```json
{
  "session_id": "alice_2026-06-10T12-30-45-123Z",
  "model": "free",
  "message": "请查询曹雪芹的 Wikidata 信息"
}
```

**成功响应（200）：**

```json
{
  "session_id": "alice_2026-06-10T12-30-45-123Z",
  "model": "free",
  "response": "..."
}
```

`response` 为模型最终回复，可能是字符串或内容块列表，取决于模型返回格式。

**错误：**

| 状态码 | 说明 |
|--------|------|
| 400 | 请求体不是 JSON、或缺少/空的 `message` |
| 403 | 非 admin 请求 Premium 模型 |
| 502 | Agent / OpenRouter 调用异常 |

---

### `POST /chat/stream`

流式对话：使用 **Server-Sent Events (SSE)** 推送增量文本与工具状态。适合前端实时展示。

**请求体：** 与 `POST /chat` 相同。

**响应：** `Content-Type: text/event-stream`，每行格式为 `data: {json}\n\n`。

**事件类型与前端展示建议：**

| `type` | 字段 | 说明 | 前端效果 |
|--------|------|------|----------|
| `status` | `message` | 阶段提示 | 显示「Model is thinking…」等等待态 |
| `tool_start` | `name`, `args`, `label` | 开始调用工具 | 显示「Searching: 曹雪芹 Wikidata…」 |
| `tool_done` | `name`, `label` | 工具执行完成 | 显示「Wikidata lookup complete」 |
| `delta` | `text` | 助手回复文本增量 | 逐字追加到气泡 |
| `done` | `session_id`, `model` | 流正常结束 | 停止 loading，记录实际使用的模型 |
| `error` | `message` | 流式过程中失败 | 展示错误提示 |

**典型 SSE 序列：**

```
data: {"type":"status","message":"Request received. Working on it…"}
data: {"type":"status","message":"Model is thinking…"}
data: {"type":"tool_start","name":"wikidata_lookup","args":{"query":"曹雪芹"},"label":"Querying Wikidata: 曹雪芹"}
data: {"type":"tool_done","name":"wikidata_lookup","label":"Wikidata lookup complete"}
data: {"type":"status","message":"Generating answer from tool results…"}
data: {"type":"delta","text":"曹雪芹（"}
data: {"type":"delta","text":"Cao Xueqin）"}
...
data: {"type":"done","session_id":"alice_2026-06-10T12-30-45-123Z","model":"free"}
```

**客户端示例：**

```bash
python test/send_request.py
```

---

### `GET /chat/sessions`

列出指定用户的会话摘要，供前端侧边栏「历史对话」使用。

**Query 参数：**

| 参数 | 必填 | 说明 |
|------|------|------|
| `username` | 是 | 用户名，非空字符串 |

**响应示例：**

```json
{
  "sessions": [
    {
      "id": "alice_2026-06-10T12-30-45-123Z",
      "title": "请查询曹雪芹的 Wikidata 信息",
      "created_at": "2026-06-10T12:30:45.123Z",
      "message_count": 4
    }
  ]
}
```

- `title`：取自该会话第一条用户消息（截断至 48 字符）
- `message_count`：用户 + 助手消息数（不含 ToolMessage）
- 按 `created_at` 降序排列

**错误：** 400（缺少 username）、500（读取 checkpoint 失败）

---

### `GET /chat/sessions/<session_id>`

获取单个会话的完整消息列表，用于点击历史条目后恢复聊天界面。

**Query 参数：** `username`（必填）

**成功响应（200）：**

```json
{
  "id": "alice_2026-06-10T12-30-45-123Z",
  "title": "请查询曹雪芹的 Wikidata 信息",
  "created_at": "2026-06-10T12:30:45.123Z",
  "messages": [
    {"role": "user", "content": "请查询曹雪芹的 Wikidata 信息"},
    {"role": "assistant", "content": "曹雪芹（Cao Xueqin）..."}
  ]
}
```

返回的消息已处理：
- 去掉 `[Server time: ...]` 前缀（仅展示层，checkpoint 中仍保留）
- 过滤 ToolMessage 和带 `tool_calls` 的中间 AIMessage

**错误：** 400、404（会话不存在或不属于该用户）

---

### `DELETE /chat/sessions/<session_id>`

删除指定会话的全部 LangGraph checkpoint。

**参数：** Query `username` 或 JSON body 中的 `username`（必填）

**成功响应：**

```json
{"ok": true, "session_id": "alice_2026-06-10T12-30-45-123Z"}
```

**效果：** 该 `session_id` 下的所有历史消息被清除；用同一 ID 再次聊天会从头开始。

**错误：** 400、404（会话不存在或不属于该用户）

## 项目结构

```
bot_backend/
├── src/
│   ├── main.py           # Flask 入口：路由、模型选择、SSE 流
│   ├── agent.py          # 本地调试脚本（含 ipdb 断点，非 Web 服务）
│   ├── auth_access.py    # 读取 auth.sqlite3，判断 is_admin
│   ├── chat_history.py   # 会话列表 / 详情 / 删除，username 归属校验
│   ├── stream_events.py  # SSE 工具事件的可读 label（如「Searching: …」）
│   └── tools/
│       ├── __init__.py   # 导出 __TIMES_TOOLS__
│       ├── time.py       # get_current_time, get_time_by_location
│       ├── search.py     # web_search (DuckDuckGo)
│       ├── fetch_page.py # fetch_page (Playwright)
│       └── wikidata.py   # wikidata_lookup
├── data/                 # 运行时生成：langgraph_checkpoints.sqlite
├── utils/
│   ├── check_db.py       # 只读查看 checkpoint（运维）
│   └── delete_thread.py  # 按 thread_id 强制删除（不校验 username）
├── test/
│   ├── send_request.py   # 流式接口调用示例
│   └── checkpoint.py     # checkpoint 调试脚本（list / show / delete）
├── api_test.py           # OpenRouter 直连测试（与主服务无关）
├── .env                  # 环境变量（勿提交）
└── README.md
```

## 运维工具

### 查看 checkpoint（不经过 HTTP）

```bash
python utils/check_db.py                              # 列出所有 thread_id
python utils/check_db.py -t <session_id>              # 查看最新 checkpoint 消息
python utils/check_db.py -t <session_id> --history --limit 20
```

### 强制删除 thread（不校验 username）

```bash
python utils/delete_thread.py -t <session_id> --yes
```

与 `DELETE /chat/sessions/<id>` 的区别：运维脚本**不检查** username 归属，适合清理脏数据或 `default` 等非标准 session。

### checkpoint 调试脚本

```bash
python test/checkpoint.py                             # 列出所有 thread
python test/checkpoint.py --show <session_id>         # 打印原始消息（含 ToolMessage）
python test/checkpoint.py --delete <session_id>       # 删除 thread
```

## 配置说明

| 配置项 | 值 | 位置 |
|--------|-----|------|
| 默认模型 | `free` → `openrouter/free` | `src/main.py` → `MODEL_OPTIONS` |
| API 基址 | `https://openrouter.ai/api/v1` | `src/main.py` → `_make_chat_model` |
| Checkpoint 路径 | `data/langgraph_checkpoints.sqlite` | `src/main.py` → `_CHECKPOINT_DB` |
| Auth DB 默认路径 | `../vite-project/usr_system/auth.sqlite3` | `src/auth_access.py` → `auth_db_path()` |
| 监听地址 | `0.0.0.0:12000` | `src/main.py` → `app.run` |

新增或修改模型：在 `MODEL_OPTIONS` 字典中添加条目，指定 `openrouter_id` 和 `tier`（`free` 或 `premium`）即可。

## 与前端的协作关系

```
┌─────────────┐     GET /chat/models?username=     ┌──────────────┐
│  Vite 前端   │ ────────────────────────────────► │              │
│  (聊天 UI)   │     POST /chat/stream             │  bot_backend │
│             │ ◄────────────────────────────────── │  :12000      │
│             │     SSE: status / tool_* / delta   │              │
│             │     GET /chat/sessions?username=   │              │
│             │     DELETE /chat/sessions/<id>     │              │
└─────────────┘                                    └──────┬───────┘
                                                          │
                    ┌─────────────────────────────────────┼──────────────────┐
                    ▼                                     ▼                  ▼
           OpenRouter API                    langgraph_checkpoints.sqlite   auth.sqlite3
           (大模型推理)                        (会话持久化)                    (admin 权限)
```

- 前端负责生成 `{username}_{timestamp}` 格式的 `session_id`
- 后端负责 Agent 推理、工具调用、checkpoint 读写、权限校验
- 两者通过 CORS 跨端口通信，无需反向代理（开发环境）

## 注意事项

- 请勿将 `.env`、`cert.pem`、`key.pem` 或真实 API Key 提交到版本库（已在 `.gitignore` 中排除）
- `src/agent.py` 含 `ipdb` 断点，仅用于本地调试 Agent 行为；生产环境请使用 `src/main.py`
- 未安装 `langgraph-checkpoint-sqlite` 时，服务重启后会话上下文全部丢失
- 删除会话优先使用 `DELETE /chat/sessions/<id>`（带 username 校验）；`utils/delete_thread.py` 仅作运维兜底
- `fetch_page` 首次使用需执行 `playwright install chromium`；否则工具调用会失败
- Premium 模型权限依赖 `AUTH_DB_PATH` 指向有效的 auth 数据库；若文件不存在，所有用户均视为非 admin
