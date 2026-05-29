"""Human-readable labels for SSE tool/status events."""

from __future__ import annotations

from typing import Any

_TOOL_START: dict[str, str] = {
    "get_current_time": "Getting the server time…",
    "get_time_by_location": "Looking up the local time…",
    "web_search": "Searching the web…",
    "fetch_page": "Fetching page content…",
    "wikidata_lookup": "Querying Wikidata…",
}

_TOOL_DONE: dict[str, str] = {
    "get_current_time": "Time lookup complete",
    "get_time_by_location": "Time zone lookup complete",
    "web_search": "Web search complete",
    "fetch_page": "Page fetch complete",
    "wikidata_lookup": "Wikidata lookup complete",
}


def _trunc(s: str, n: int = 100) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else f"{s[:n]}…"


def safe_tool_args(args: Any) -> dict[str, str]:
    if not isinstance(args, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in args.items():
        out[str(k)] = _trunc(str(v), 120)
    return out


def tool_start_label(name: str, args: dict[str, Any] | None) -> str:
    base = _TOOL_START.get(name, f"Calling tool {name}…")
    a = args or {}
    if name == "get_time_by_location" and a.get("location"):
        return f"Looking up local time for {_trunc(str(a['location']), 60)}…"
    if name == "web_search" and a.get("query"):
        return f"Searching: {_trunc(str(a['query']))}"
    if name == "fetch_page" and a.get("url"):
        return f"Fetching: {_trunc(str(a['url']))}"
    if name == "wikidata_lookup" and a.get("query"):
        return f"Querying Wikidata: {_trunc(str(a['query']))}"
    if a:
        detail = ", ".join(f"{k}={v}" for k, v in safe_tool_args(a).items())
        return f"{base.rstrip('…')} ({detail})"
    return base


def tool_done_label(name: str) -> str:
    return _TOOL_DONE.get(name, f"{name} complete")
