import json
import re
from urllib.parse import urlparse

from langchain_core.tools import tool

_USER_AGENT = "Mozilla/5.0 (compatible; BotBackend/1.0; +https://openrouter.ai)"
_FETCH_TIMEOUT_MS = 20_000
_WAIT_NETWORK_IDLE_MS = 3_000


def _html_to_text(raw: str) -> str:
    import html as html_mod

    s = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    s = re.sub(r"(?is)<br\s*/?>", "\n", s)
    s = re.sub(r"(?is)</(p|h[1-6]|li|pre|blockquote|section|article)>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html_mod.unescape(s)
    return _compress_text(s)


def _compress_text(s: str) -> str:
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    lines = [ln.strip() for ln in s.split("\n") if ln.strip()]
    s = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _fetch_url_text(url: str) -> tuple[str, str | None]:
    """Returns (text, error). Uses headless Chromium via Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return "", "missing package. Run: pip install playwright && playwright install chromium"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            page = browser.new_page(user_agent=_USER_AGENT)
            page.goto(url, wait_until="domcontentloaded", timeout=_FETCH_TIMEOUT_MS)
            try:
                page.wait_for_load_state("networkidle", timeout=_WAIT_NETWORK_IDLE_MS)
            except Exception:
                pass
            text = page.locator("body").inner_text(timeout=5000)
        finally:
            browser.close()

    text = _compress_text(text or "")
    if not text:
        return "", "empty page (no visible text)"
    return text, None


@tool
def fetch_page(url: str, max_chars: int = 12000) -> str:
    """Fetch a web page by URL with Playwright (renders JS) and return plain text for the LLM. Use after web_search when you need full page content."""
    print(f"fetch_page called with url: {url} and max_chars: {max_chars}")
    u = (url or "").strip()
    if not u:
        return "Error: empty url."
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        return "Error: url must be http or https with a host."

    try:
        cap = int(max_chars)
    except (TypeError, ValueError):
        cap = 12000
    cap = max(500, min(cap, 50000))

    try:
        text, warn = _fetch_url_text(u)
    except Exception as e:
        return f"Error: fetch failed: {e}"

    if warn and not text:
        return f"Error: {warn}"
    if not text:
        return json.dumps({"url": u, "content": "(empty page)"}, ensure_ascii=False)

    truncated = len(text) > cap
    if truncated:
        text = text[:cap] + "…"
    out = {"url": u, "content": text, "truncated": truncated}
    if warn:
        out["note"] = warn
    return json.dumps(out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    print(fetch_page.invoke({"url": "https://docs.python.org/3/library/asyncio.html", "max_chars": 3000}))
