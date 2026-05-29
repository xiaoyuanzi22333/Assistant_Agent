import json

import requests

url = "http://localhost:12000/chat/stream"

data = {
    "session_id": "hoho_test_0xx",
    # "message": "So what tools do you need to complete the task?",
    # "message": "tell me what happend this week",
    # "message": "tell me what happened today"
    # "message": "tell me whats the content of the page https://www.baidu.com"
    "message": "请只用工具查询：曹雪芹的 Wikidata 结构化信息（职业、国籍、出生地），并列出 entity_id 和至少 3 条 claims。"
}

with requests.post(url, json=data, stream=True, timeout=120) as response:
    response.raise_for_status()
    for line in response.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        raw = line[len("data:") :].strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        t = obj.get("type")
        if t == "delta":
            # 每条 SSE 一段立刻打一行，方便看出是一 chunk 一 chunk 到的
            print(obj.get("text", ""), flush=True, end="")
        elif t == "done":
            print(f"[done] session_id={obj.get('session_id')!r}")
        elif t == "error":
            print(f"[error] {obj.get('message')!r}")
