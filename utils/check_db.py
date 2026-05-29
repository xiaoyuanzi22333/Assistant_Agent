"""Inspect LangGraph SQLite checkpoints (read-only)."""
from __future__ import annotations

import argparse
import os
import sqlite3
import textwrap

from langchain_core.messages import BaseMessage

try:
    from langgraph.checkpoint.sqlite import SqliteSaver  # type: ignore[import-not-found]
except ImportError as e:
    raise SystemExit(
        "pip install langgraph-checkpoint-sqlite\n" f"({e})"
    ) from e

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_DB_PATH = os.path.join(_ROOT, "data", "langgraph_checkpoints.sqlite")


def _open_saver() -> SqliteSaver:
    if not os.path.isfile(_DB_PATH):
        raise SystemExit(f"Database not found: {_DB_PATH}")

    conn = sqlite3.connect(_DB_PATH, check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return saver


def list_thread_ids(db_path: str = _DB_PATH) -> list[str]:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id;")
    rows = [r[0] for r in cur.fetchall()]
    conn.close()
    return rows


def _message_body_text(m: BaseMessage) -> str:
    content = getattr(m, "content", "")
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


def _display_text(s: str) -> str:
    return (
        s.replace("\u202f", " ")
        .replace("\u00a0", " ")
        .replace("\u2007", " ")
        .replace("\u2060", "")
    )


def _print_one_message(m, index: int) -> None:
    if isinstance(m, BaseMessage):
        typ = m.type if hasattr(m, "type") else type(m).__name__
        name = getattr(m, "name", None) or ""
        extra = f" name={name!r}" if name else ""
        print(f"  [{index}] {typ}{extra}:")
        body = _display_text(_message_body_text(m))
        if not body:
            print("      (empty)")
            return
        for line in body.splitlines():
            print(f"      {line}")
        return
    print(f"  [{index}] {type(m).__name__}:")
    print(textwrap.indent(str(m), "      "))


def _print_messages(msgs, title: str) -> None:
    print(title)
    if not msgs:
        print("  (empty)")
        return
    for i, m in enumerate(msgs):
        _print_one_message(m, i)


def print_latest(saver, thread_id: str) -> None:
    cfg = {"configurable": {"thread_id": thread_id}}
    tup = saver.get_tuple(cfg)
    print(f"\n=== thread_id={thread_id!r} (latest checkpoint) ===")
    if tup is None:
        print("(no checkpoint for this thread)")
        return
    print("checkpoint_id:", tup.config.get("configurable", {}).get("checkpoint_id"))
    print("metadata:", tup.metadata)
    ch = tup.checkpoint.get("channel_values") or {}
    msgs = ch.get("messages")
    _print_messages(msgs, "messages:")
    if tup.pending_writes:
        print("pending_writes:", len(tup.pending_writes), "entries")


def print_history(saver, thread_id: str, limit: int) -> None:
    cfg = {"configurable": {"thread_id": thread_id}}
    print(f"\n=== history thread_id={thread_id!r} (newest first, limit={limit}) ===")
    n = 0
    for tup in saver.list(cfg, limit=limit):
        print(f"\n--- #{n} checkpoint_id={tup.config['configurable'].get('checkpoint_id')} ---")
        print("metadata:", tup.metadata)
        ch = tup.checkpoint.get("channel_values") or {}
        msgs = ch.get("messages")
        _print_messages(msgs, "messages:")
        n += 1
    if n == 0:
        print("(no checkpoints)")


def main() -> None:
    p = argparse.ArgumentParser(description="List threads and print checkpoints (read-only).")
    p.add_argument("--thread", "-t", help="Thread id to print.")
    p.add_argument("--history", action="store_true", help="With --thread, list checkpoint history.")
    p.add_argument("--limit", type=int, default=20, help="Max checkpoints for --history.")
    args = p.parse_args()

    print("DB:", _DB_PATH)
    for tid in list_thread_ids():
        print(" ", tid)

    if not args.thread:
        return

    saver = _open_saver()
    if args.history:
        print_history(saver, args.thread, args.limit)
    else:
        print_latest(saver, args.thread)


if __name__ == "__main__":
    main()
