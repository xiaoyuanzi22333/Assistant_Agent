import json
from importlib import import_module
from typing import Any

from langchain_core.tools import tool


def _ddgs_class() -> Any | None:
    for mod in ("ddgs", "duckduckgo_search"):
        try:
            return getattr(import_module(mod), "DDGS", None)
        except ImportError:
            continue
    return None


_DDGS = _ddgs_class()


@tool
def web_search(query: str, max_results: int = 8) -> str:
    """Search the web via DuckDuckGo for facts, documentation, or recent events. Prefer short focused queries."""
    print("web_search called")
    if _DDGS is None:
        return "Error: missing package. Run: pip install ddgs  (or: pip install duckduckgo-search)"
    q = (query or "").strip()
    if not q:
        return "Error: empty query."
    try:
        n = int(max_results)
    except (TypeError, ValueError):
        n = 8
    n = max(1, min(n, 15))
    try:
        with _DDGS() as ddgs:
            hits = list(ddgs.text(q, max_results=n))
    except Exception as e:
        return f"Error: search failed: {e}"
    if not hits:
        return "No results found."
    rows = []
    for i, h in enumerate(hits, 1):
        title = (h.get("title") or "").strip()
        url = (h.get("href") or h.get("url") or "").strip()
        body = (h.get("body") or "").replace("\n", " ").strip()
        if len(body) > 500:
            body = body[:500] + "…"
        rows.append({"rank": i, "title": title, "url": url, "snippet": body})
    return json.dumps(rows, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    demo = web_search.invoke({"query": "LangChain create_agent", "max_results": 3})
    print(demo)
