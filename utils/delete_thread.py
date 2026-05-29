"""Delete all LangGraph checkpoints for a specific thread."""
from __future__ import annotations

import argparse
import os
import sqlite3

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


def delete_thread(thread_id: str) -> None:
    saver = _open_saver()
    saver.delete_thread(thread_id)
    print(f"Deleted all checkpoints for thread_id={thread_id!r}")


def main() -> None:
    p = argparse.ArgumentParser(description="Delete all checkpoints for a thread.")
    p.add_argument("--thread", "-t", required=True, help="Thread id to delete.")
    p.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Confirm destructive delete.",
    )
    args = p.parse_args()

    if not args.yes:
        p.error("destructive operation; add --yes to confirm")

    print("DB:", _DB_PATH)
    delete_thread(args.thread)


if __name__ == "__main__":
    main()
