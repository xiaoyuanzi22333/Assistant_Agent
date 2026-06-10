"""Read and delete LangGraph checkpoint threads for chat history APIs."""
from __future__ import annotations

import os
import re
import sqlite3
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

_SERVER_TIME_RE = re.compile(
    r"^\[Server time: [^\]]+\] Authoritative for today/now; chat history dates may be stale\.\n\n",
    re.MULTILINE,
)
_SESSION_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2})-(\d{2})-(\d{2})-(\d+)Z$")


def session_belongs_to_user(session_id: str, username: str) -> bool:
    prefix = f"{username}_"
    return session_id.startswith(prefix) and len(session_id) > len(prefix)


def parse_session_created_at(session_id: str, username: str) -> str | None:
    """Recover ISO timestamp embedded in `{username}_{iso-with-dashes}`."""
    prefix = f"{username}_"
    if not session_id.startswith(prefix):
        return None
    ts = session_id[len(prefix) :]
    m = _SESSION_TS_RE.fullmatch(ts)
    if not m:
        return None
    return f"{m.group(1)}:{m.group(2)}:{m.group(3)}.{m.group(4)}Z"


def list_thread_ids(db_path: str) -> list[str]:
    if not os.path.isfile(db_path):
        return []
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id")
        return [row[0] for row in cur.fetchall()]
    finally:
        conn.close()


def list_sessions_for_user(checkpointer: Any, db_path: str, username: str) -> list[dict]:
    prefix = f"{username}_"
    thread_ids = [tid for tid in list_thread_ids(db_path) if tid.startswith(prefix)]
    sessions: list[dict] = []
    for thread_id in thread_ids:
        detail = get_session_detail(checkpointer, thread_id, username)
        if detail is None:
            continue
        sessions.append(
            {
                "id": detail["id"],
                "title": detail["title"],
                "created_at": detail["created_at"],
                "message_count": len(detail["messages"]),
            }
        )
    sessions.sort(key=lambda s: s["created_at"] or "", reverse=True)
    return sessions


def get_session_detail(checkpointer: Any, session_id: str, username: str) -> dict | None:
    if not session_belongs_to_user(session_id, username):
        return None

    cfg = {"configurable": {"thread_id": session_id}}
    tup = checkpointer.get_tuple(cfg)
    if tup is None:
        return None

    raw_messages = (tup.checkpoint.get("channel_values") or {}).get("messages") or []
    messages = messages_for_display(raw_messages)
    if not messages:
        return None

    first_user = next((m["content"] for m in messages if m["role"] == "user"), "")
    title = _title_from_text(first_user)
    created_at = parse_session_created_at(session_id, username) or ""

    return {
        "id": session_id,
        "title": title,
        "created_at": created_at,
        "messages": messages,
    }


def delete_session(checkpointer: Any, session_id: str, username: str) -> bool:
    if not session_belongs_to_user(session_id, username):
        return False
    checkpointer.delete_thread(session_id)
    return True


def messages_for_display(raw_messages: list[Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for msg in raw_messages:
        if isinstance(msg, ToolMessage):
            continue
        if isinstance(msg, HumanMessage):
            content = _strip_server_time(_message_body_text(msg))
            if content:
                out.append({"role": "user", "content": content})
            continue
        if isinstance(msg, AIMessage):
            if msg.tool_calls:
                continue
            content = _message_body_text(msg).strip()
            if content:
                out.append({"role": "assistant", "content": content})
    return out


def _title_from_text(text: str) -> str:
    t = text.strip().replace("\n", " ")
    if not t:
        return "New chat"
    return t[:48] + "…" if len(t) > 48 else t


def _strip_server_time(text: str) -> str:
    return _SERVER_TIME_RE.sub("", text, count=1).strip()


def _message_body_text(msg: BaseMessage) -> str:
    content = getattr(msg, "content", "")
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and "text" in block:
                parts.append(str(block["text"]))
            else:
                parts.append(str(block))
        return "".join(parts)
    if isinstance(content, str):
        return content
    return str(content)
