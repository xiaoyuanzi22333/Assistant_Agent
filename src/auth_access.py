"""Look up usr_system auth DB for admin checks (shared sqlite)."""
from __future__ import annotations

import os
import sqlite3

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def auth_db_path() -> str:
    return os.getenv(
        "AUTH_DB_PATH",
        os.path.normpath(os.path.join(_ROOT, "..", "vite-project", "usr_system", "auth.sqlite3")),
    )


def username_from_session_id(session_id: str) -> str | None:
    if not session_id or session_id == "default":
        return None
    idx = session_id.find("_")
    if idx <= 0:
        return None
    return session_id[:idx]


def is_admin_user(username: str | None) -> bool:
    if not username or not username.strip():
        return False
    path = auth_db_path()
    if not os.path.isfile(path):
        return False
    conn = sqlite3.connect(path)
    try:
        row = conn.execute(
            "SELECT is_admin FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
        return bool(row and row[0])
    finally:
        conn.close()
