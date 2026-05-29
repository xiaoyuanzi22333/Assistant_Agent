import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from langchain_core.tools import tool

_API = "https://www.wikidata.org/w/api.php"
_UA = "BotBackend/1.0 (https://github.com; literary-data-bot)"
_TIMEOUT = 15
_QID_RE = re.compile(r"^Q\d+$", re.I)


def _api(params: dict[str, str]) -> dict[str, Any]:
    q = {**params, "format": "json"}
    req = Request(f"{_API}?{urlencode(q)}", headers={"User-Agent": _UA})
    with urlopen(req, timeout=_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _label(obj: dict[str, Any] | None, lang: str) -> str:
    if not obj:
        return ""
    labels = obj.get("labels") or {}
    if lang in labels:
        return (labels[lang].get("value") or "").strip()
    if "en" in labels:
        return (labels["en"].get("value") or "").strip()
    for v in labels.values():
        if isinstance(v, dict) and v.get("value"):
            return str(v["value"]).strip()
    return ""


def _search(query: str, lang: str, limit: int) -> list[dict[str, str]]:
    data = _api({
        "action": "wbsearchentities",
        "search": query,
        "language": lang,
        "limit": str(limit),
    })
    rows: list[dict[str, str]] = []
    for hit in data.get("search") or []:
        eid = (hit.get("id") or "").strip()
        if not eid:
            continue
        rows.append({
            "entity_id": eid,
            "label": (hit.get("label") or "").strip(),
            "description": (hit.get("description") or "").strip(),
            "url": (hit.get("concepturi") or f"https://www.wikidata.org/wiki/{eid}"),
        })
    return rows


def _fetch_labels(ids: list[str], lang: str) -> dict[str, str]:
    if not ids:
        return {}
    out: dict[str, str] = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i : i + 50]
        data = _api({
            "action": "wbgetentities",
            "ids": "|".join(chunk),
            "props": "labels",
            "languages": f"{lang}|en",
        })
        for eid, ent in (data.get("entities") or {}).items():
            if eid == "-1":
                continue
            out[eid] = _label(ent, lang) or eid
    return out


def _snak_value(datavalue: dict[str, Any] | None, labels: dict[str, str]) -> str:
    if not datavalue:
        return ""
    typ = datavalue.get("type")
    val = datavalue.get("value")
    if typ == "wikibase-entityid" and isinstance(val, dict):
        qid = val.get("id") or ""
        return labels.get(qid, qid)
    if typ == "string":
        return str(val)
    if typ == "monolingualtext" and isinstance(val, dict):
        return str(val.get("text") or "")
    if typ == "time" and isinstance(val, dict):
        return (val.get("time") or "").lstrip("+").rstrip("Z")[:10]
    if typ == "quantity" and isinstance(val, dict):
        amount = val.get("amount", "")
        unit = val.get("unit", "")
        if unit.startswith("http"):
            unit = unit.rsplit("/", 1)[-1]
        return f"{amount} {unit}".strip()
    if typ == "globecoordinate" and isinstance(val, dict):
        return f"{val.get('latitude')}, {val.get('longitude')}"
    return str(val) if val is not None else ""


def _entity_facts(ent: dict[str, Any], lang: str, max_claims: int) -> dict[str, Any]:
    eid = ent.get("id") or ""
    desc = ""
    descriptions = ent.get("descriptions") or {}
    if lang in descriptions:
        desc = (descriptions[lang].get("value") or "").strip()
    elif "en" in descriptions:
        desc = (descriptions["en"].get("value") or "").strip()

    facts: list[dict[str, str]] = []
    prop_ids: list[str] = []
    value_ids: list[str] = []
    claims = ent.get("claims") or {}

    for pid, stmts in list(claims.items())[: max_claims * 2]:
        if not stmts:
            continue
        prop_ids.append(pid)
        snak = (stmts[0] or {}).get("mainsnak") or {}
        dv = snak.get("datavalue")
        if snak.get("snaktype") == "value" and dv and dv.get("type") == "wikibase-entityid":
            vid = (dv.get("value") or {}).get("id")
            if vid:
                value_ids.append(vid)

    prop_labels = _fetch_labels(list(dict.fromkeys(prop_ids)), lang)
    value_labels = _fetch_labels(list(dict.fromkeys(value_ids)), lang)
    all_labels = {**prop_labels, **value_labels}

    for pid, stmts in claims.items():
        if len(facts) >= max_claims:
            break
        snak = (stmts[0] or {}).get("mainsnak") or {}
        if snak.get("snaktype") != "value":
            continue
        val = _snak_value(snak.get("datavalue"), all_labels)
        if not val:
            continue
        facts.append({"property": prop_labels.get(pid, pid), "value": val})

    wiki = ""
    sl = (ent.get("sitelinks") or {}).get(f"{lang}wiki") or (ent.get("sitelinks") or {}).get("enwiki")
    if sl:
        title = sl.get("title") or ""
        site = f"{lang}.wikipedia.org" if (ent.get("sitelinks") or {}).get(f"{lang}wiki") else "en.wikipedia.org"
        wiki = f"https://{site}/wiki/{title.replace(' ', '_')}"

    return {
        "entity_id": eid,
        "label": _label(ent, lang),
        "description": desc,
        "wikipedia": wiki,
        "url": f"https://www.wikidata.org/wiki/{eid}",
        "claims": facts,
    }


def _load_entities(ids: list[str], lang: str, max_claims: int) -> list[dict[str, Any]]:
    if not ids:
        return []
    data = _api({
        "action": "wbgetentities",
        "ids": "|".join(ids),
        "props": "labels|descriptions|claims|sitelinks",
        "languages": f"{lang}|en",
    })
    rows: list[dict[str, Any]] = []
    for eid in ids:
        ent = (data.get("entities") or {}).get(eid)
        if not ent or eid == "-1":
            continue
        rows.append(_entity_facts(ent, lang, max_claims))
    return rows


@tool
def wikidata_lookup(
    query: str = "",
    entity_id: str = "",
    language: str = "zh",
    max_results: int = 5,
    max_claims: int = 20,
) -> str:
    """Look up structured facts from Wikidata by name or Q-id (e.g. Q12345). Use for authors, works, places, dates—not news or arbitrary web pages."""
    print(f"wikidata_lookup called query={query!r} entity_id={entity_id!r}")
    lang = (language or "zh").strip() or "zh"
    q = (query or "").strip()
    eid = (entity_id or "").strip().upper()

    try:
        n = int(max_results)
    except (TypeError, ValueError):
        n = 5
    n = max(1, min(n, 10))
    try:
        mc = int(max_claims)
    except (TypeError, ValueError):
        mc = 20
    mc = max(5, min(mc, 40))

    try:
        if eid and _QID_RE.match(eid):
            rows = _load_entities([eid], lang, mc)
            if not rows:
                return f"Error: entity {eid} not found."
            return json.dumps({"entities": rows}, ensure_ascii=False, indent=2)

        if q and _QID_RE.match(q.upper()):
            rows = _load_entities([q.upper()], lang, mc)
            if not rows:
                return f"Error: entity {q.upper()} not found."
            return json.dumps({"entities": rows}, ensure_ascii=False, indent=2)

        if not q:
            return "Error: empty query."

        hits = _search(q, lang, n)
        if not hits:
            return "No Wikidata entities found."

        detail_ids = [h["entity_id"] for h in hits[: min(3, n)]]
        detailed = {r["entity_id"]: r for r in _load_entities(detail_ids, lang, mc)}
        out: list[dict[str, Any]] = []
        for h in hits:
            row = dict(h)
            if h["entity_id"] in detailed:
                row["facts"] = detailed[h["entity_id"]]
            out.append(row)

        return json.dumps({"query": q, "language": lang, "results": out}, ensure_ascii=False, indent=2)
    except HTTPError as e:
        return f"Error: HTTP {e.code}"
    except URLError as e:
        return f"Error: request failed: {e.reason}"
    except Exception as e:
        return f"Error: wikidata failed: {e}"


if __name__ == "__main__":
    print(wikidata_lookup.invoke({"query": "曹雪芹"}))
    print(wikidata_lookup.invoke({"entity_id": "Q182329"}))
