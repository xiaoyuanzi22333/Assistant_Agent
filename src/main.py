import datetime
import flask
import json
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

app = flask.Flask(__name__)

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_openai import ChatOpenAI

from src.auth_access import is_admin_user, username_from_session_id
from src.chat_history import delete_session, get_session_detail, list_sessions_for_user
from src.stream_events import safe_tool_args, tool_done_label, tool_start_label

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DATA_DIR = os.path.join(_ROOT, "data")
_CHECKPOINT_DB = os.path.join(_DATA_DIR, "langgraph_checkpoints.sqlite")

try:
    # 此处默认使用sqlite3作为checkpoint
    import sqlite3
    from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore[import-not-found]

    os.makedirs(_DATA_DIR, exist_ok=True)
    _checkpoint_conn = sqlite3.connect(_CHECKPOINT_DB, check_same_thread=False)
    checkpointer = SqliteSaver(_checkpoint_conn)
    checkpointer.setup()
except ImportError:
    from langgraph.checkpoint.memory import InMemorySaver

    print(
        "langgraph-checkpoint-sqlite not installed; using InMemorySaver. "
        "Install: pip install langgraph-checkpoint-sqlite"
    )
    checkpointer = InMemorySaver()

MODEL_OPTIONS: dict[str, dict[str, str]] = {
    "free": {"label": "Free", "openrouter_id": "openrouter/free", "tier": "free"},
    "deepseekv4": {
        "label": "DeepSeek V4",
        "openrouter_id": "deepseek/deepseek-v4-flash",
        "tier": "premium",
    },
    "qwen25": {
        "label": "Qwen 2.5",
        "openrouter_id": "qwen/qwen-2.5-72b-instruct",
        "tier": "premium",
    },
    "llama31": {
        "label": "Meta Llama 3.1",
        "openrouter_id": "meta-llama/llama-3.1-70b-instruct",
        "tier": "premium",
    },
}
FREE_MODEL_KEY = "free"
DEFAULT_MODEL_KEY = FREE_MODEL_KEY

from src.tools import __TIMES_TOOLS__

# 与 agent.py 对齐；工具以 __TIMES_TOOLS__ 为准
SYSTEM_PROMPT = """
You are a literary data assistant.
Provide users with accurate and concise replay.
Use `web_search` when the user needs up-to-date or external information; cite tool results, do not invent sources.
Use `wikidata_lookup` for structured facts about people, works, places, awards, dates (by name or Q-id); prefer it over web search for stable encyclopedic data.
Use `fetch_page` with a URL from search (or given by the user) when snippets are not enough; ground answers in returned page text.
Each turn includes a [Server time: ...] line: treat it as the authoritative now; ignore stale dates in chat history.
"""

# Disk: data/langgraph_checkpoints.sqlite (needs langgraph-checkpoint-sqlite). Else InMemorySaver.

_agents: dict[str, object] = {}


def _make_chat_model(openrouter_id: str) -> ChatOpenAI:
    return ChatOpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=os.getenv("OPENROUTER_API_KEY"),
        model=openrouter_id,
    )


def get_agent(model_key: str):
    key = model_key if model_key in MODEL_OPTIONS else DEFAULT_MODEL_KEY
    if key not in _agents:
        openrouter_id = MODEL_OPTIONS[key]["openrouter_id"]
        _agents[key] = create_agent(
            model=_make_chat_model(openrouter_id),
            tools=__TIMES_TOOLS__,
            system_prompt=SYSTEM_PROMPT,
            checkpointer=checkpointer,
        )
    return _agents[key]


def _model_key_from_body(data: dict) -> str:
    raw = data.get("model")
    if isinstance(raw, str) and raw.strip():
        key = raw.strip()
        if key == "default":
            key = FREE_MODEL_KEY
        if key in MODEL_OPTIONS:
            return key
    return DEFAULT_MODEL_KEY


def _authorize_model(model_key: str, session_id: str) -> tuple[str | None, str | None]:
    key = model_key if model_key in MODEL_OPTIONS else DEFAULT_MODEL_KEY
    if MODEL_OPTIONS[key].get("tier", "premium") == "free":
        return key, None
    username = username_from_session_id(session_id)
    if is_admin_user(username):
        return key, None
    return None, "Premium models require admin access."


def _resolve_model_for_request(data: dict, session_id: str) -> tuple[str | None, str | None]:
    return _authorize_model(_model_key_from_body(data), session_id)


def _messages_for_turn(user_text: str) -> list[dict]:
    """
    Add a [Server time: ...] line to the user message.
    """
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ctx = f"[Server time: {now}] Authoritative for today/now; chat history dates may be stale."
    return [
        {"role": "user", "content": f"{ctx}\n\n{user_text}"},
    ]


def _sse_line(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _assistant_chunk_text(msg: AIMessageChunk) -> str:
    c = msg.content
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        out: list[str] = []
        for block in c:
            if isinstance(block, str):
                out.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                out.append(str(block.get("text") or ""))
        return "".join(out)
    return ""


def _session_id_from_request() -> str:
    """
    Get the session ID from the request.
    """
    if flask.request.method != "POST":
        return "-"
    data = flask.request.get_json(silent=True)
    if not isinstance(data, dict):
        return "-"
    return str(data.get("session_id") or "default")


@app.after_request
def _cors_headers(response):
    """Allow browser clients (e.g. Vite on another port) to call chat APIs."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Accept"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
    return response


@app.route("/chat", methods=["OPTIONS"])
@app.route("/chat/stream", methods=["OPTIONS"])
@app.route("/chat/models", methods=["OPTIONS"])
@app.route("/chat/sessions", methods=["OPTIONS"])
@app.route("/chat/sessions/<session_id>", methods=["OPTIONS"])
def _chat_preflight(session_id=None):
    return "", 204


def _username_from_request() -> str | None:
    username = flask.request.args.get("username")
    if isinstance(username, str) and username.strip():
        return username.strip()
    if flask.request.method in ("POST", "DELETE"):
        data = flask.request.get_json(silent=True)
        if isinstance(data, dict):
            body_user = data.get("username")
            if isinstance(body_user, str) and body_user.strip():
                return body_user.strip()
    return None


@app.before_request
def _log_request_received():
    """
    Log the request received.
    """
    ts = datetime.datetime.now().strftime("%d/%b/%Y %H:%M:%S")
    sid = _session_id_from_request()
    print(
        f"{flask.request.remote_addr} - - [{ts}] --> "
        f"{flask.request.method} {flask.request.path} session_id={sid}",
        flush=True,
    )


@app.route("/")
def index():
    return flask.jsonify({"message": "Hello, World!"})


@app.route("/chat/models", methods=["GET"])
def chat_models_list():
    username = _username_from_request()
    admin = is_admin_user(username)
    models = [
        {
            "id": key,
            "label": meta["label"],
            "tier": meta.get("tier", "premium"),
            "default": key == DEFAULT_MODEL_KEY,
        }
        for key, meta in MODEL_OPTIONS.items()
        if admin or meta.get("tier") == "free"
    ]
    return flask.jsonify({"models": models, "default": DEFAULT_MODEL_KEY})


@app.route("/chat/sessions", methods=["GET"])
def chat_sessions_list():
    username = _username_from_request()
    if not username:
        return flask.jsonify({"error": "Query `username` (non-empty string) required"}), 400

    try:
        sessions = list_sessions_for_user(checkpointer, _CHECKPOINT_DB, username)
    except Exception as e:
        print(f"List sessions failed: {e}")
        return flask.jsonify({"error": "Failed to load chat history"}), 500
    return flask.jsonify({"sessions": sessions})


@app.route("/chat/sessions/<session_id>", methods=["GET"])
def chat_session_detail(session_id: str):
    username = _username_from_request()
    if not username:
        return flask.jsonify({"error": "Query `username` (non-empty string) required"}), 400

    detail = get_session_detail(checkpointer, session_id, username)
    if detail is None:
        return flask.jsonify({"error": "Session not found"}), 404
    return flask.jsonify(detail)


@app.route("/chat/sessions/<session_id>", methods=["DELETE"])
def chat_session_delete(session_id: str):
    username = _username_from_request()
    if not username:
        return flask.jsonify({"error": "Query `username` (non-empty string) required"}), 400

    if not delete_session(checkpointer, session_id, username):
        return flask.jsonify({"error": "Session not found"}), 404
    return flask.jsonify({"ok": True, "session_id": session_id})


@app.route("/chat", methods=["POST"])
def chat():
    data = flask.request.get_json(silent=True)
    if not isinstance(data, dict):
        return flask.jsonify({"error": "JSON object body required"}), 400

    session_id = str(data.get("session_id") or "default")
    model_key, model_error = _resolve_model_for_request(data, session_id)
    if model_error:
        return flask.jsonify({"error": model_error}), 403
    user_text = data.get("message")
    if not isinstance(user_text, str) or not user_text.strip():
        return flask.jsonify({"error": "Field `message` (non-empty string) required"}), 400

    try:
        agent_result = get_agent(model_key).invoke(
            {"messages": _messages_for_turn(user_text)},
            config={"configurable": {"thread_id": session_id}},
        )
    except Exception as e:
        print(f"Chat request failed: {e}")
        return flask.jsonify({"error": "Chat request failed"}), 502

    last = agent_result["messages"][-1]
    blocks = getattr(last, "content_blocks", None)
    reply = list(blocks) if blocks else getattr(last, "content", "")

    return flask.jsonify({"response": reply, "session_id": session_id, "model": model_key})


@app.route("/chat/stream", methods=["POST"])
def chat_stream():
    data = flask.request.get_json(silent=True)
    if not isinstance(data, dict):
        return flask.jsonify({"error": "JSON object body required"}), 400

    session_id = str(data.get("session_id") or "default")
    model_key, model_error = _resolve_model_for_request(data, session_id)
    if model_error:
        return flask.jsonify({"error": model_error}), 403
    user_text = data.get("message")
    if not isinstance(user_text, str) or not user_text.strip():
        return flask.jsonify({"error": "Field `message` (non-empty string) required"}), 400

    agent = get_agent(model_key)
    cfg = {"configurable": {"thread_id": session_id}}
    inp = {"messages": _messages_for_turn(user_text)}

    def generate():
        emitted_tool_starts: set[str] = set()
        try:
            model_label = MODEL_OPTIONS[model_key]["label"]
            yield _sse_line(
                {"type": "status", "message": f"Request received. Working on it…"}
            )
            for chunk in agent.stream(inp, config=cfg, stream_mode=["messages", "updates"]):
                if not isinstance(chunk, tuple) or len(chunk) < 2:
                    continue
                mode, payload = chunk[0], chunk[1]

                if mode == "updates" and isinstance(payload, dict):
                    for node, state in payload.items():
                        if node == "model":
                            yield _sse_line({"type": "status", "message": "Model is thinking…"})
                        if not isinstance(state, dict):
                            continue
                        for msg in state.get("messages") or []:
                            if isinstance(msg, AIMessage):
                                for tc in msg.tool_calls or []:
                                    tname = str(tc.get("name") or "")
                                    if not tname:
                                        continue
                                    key = f"{tname}:{json.dumps(tc.get('args') or {}, sort_keys=True, default=str)}"
                                    if key in emitted_tool_starts:
                                        continue
                                    emitted_tool_starts.add(key)
                                    args = tc.get("args") if isinstance(tc.get("args"), dict) else {}
                                    yield _sse_line(
                                        {
                                            "type": "tool_start",
                                            "name": tname,
                                            "args": safe_tool_args(args),
                                            "label": tool_start_label(tname, args),
                                        }
                                    )
                            elif isinstance(msg, ToolMessage):
                                tname = str(msg.name or "tool")
                                yield _sse_line(
                                    {
                                        "type": "tool_done",
                                        "name": tname,
                                        "label": tool_done_label(tname),
                                    }
                                )
                                yield _sse_line(
                                    {"type": "status", "message": "Generating answer from tool results…"}
                                )
                    continue

                if mode == "messages" and isinstance(payload, tuple) and payload:
                    msg = payload[0]
                    if isinstance(msg, AIMessageChunk):
                        text = _assistant_chunk_text(msg)
                        if text:
                            yield _sse_line({"type": "delta", "text": text})

            print("Chat stream done, session_id:", session_id, "model:", model_key)
            yield _sse_line({"type": "done", "session_id": session_id, "model": model_key})
        except Exception as e:
            print(f"Chat stream failed: {e}")
            yield _sse_line({"type": "error", "message": "Chat stream failed"})

    return flask.Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    app.run(debug=False, port=12000, host="0.0.0.0", use_reloader=False)
