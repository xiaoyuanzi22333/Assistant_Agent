import flask
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv

load_dotenv()

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from langchain.agents import create_agent
from langgraph.checkpoint.memory import InMemorySaver

import json
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler


def _display_text(s: str) -> str:
    return s.replace("\u202f", " ").replace("\u00a0", " ").replace("\u2007", " ").replace("\u2060", "")


def _message_content_plain(m: Any) -> str:
    c = getattr(m, "content", None)
    if isinstance(c, list):
        parts: list[str] = []
        for block in c:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
                elif "text" in block:
                    parts.append(str(block["text"]))
                else:
                    parts.append(str(block))
            else:
                parts.append(str(block))
        return "".join(parts)
    if isinstance(c, str):
        return c
    return str(c) if c is not None else ""


def _pretty_print_message(m: Any, index: int) -> None:
    typ = m.type if hasattr(m, "type") else type(m).__name__
    print(f"  [{index}] {typ}:")
    body = _display_text(_message_content_plain(m))
    if body:
        for line in body.splitlines():
            print(f"      {line}")
    else:
        print("      (empty content)")
    tc = getattr(m, "tool_calls", None)
    if tc:
        print("      tool_calls:")
        for line in json.dumps(tc, ensure_ascii=False, indent=8).splitlines():
            print(f"      {line}")


class DumpChatModelInputHandler(BaseCallbackHandler):
    """每次底层 ChatModel 被调用时，打印 messages + 请求里带的 tools 等。"""
    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list,
        *,
        invocation_params: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        print("\n" + "=" * 72)
        print("[ChatModel] messages ->")
        # 有的版本是 List[List[BaseMessage]]（batch），有的是一层 list，都打印出来
        for batch_i, batch in enumerate(messages if messages and isinstance(messages[0], list) else [messages]):
            print(f"--- batch {batch_i} ---")
            for j, m in enumerate(batch):
                _pretty_print_message(m, j)
        if invocation_params:
            print("\n[ChatModel] invocation_params (含 tools / tool_choice 等) ->")
            # tools 可能很长，按需改成只打印前 N 个
            safe = {k: v for k, v in invocation_params.items()}
            print(json.dumps(safe, indent=2, ensure_ascii=False, default=str))
        print("=" * 72 + "\n")

# bind_tools returns a Runnable, not ChatOpenAI — name them separately.
chat_model = ChatOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"),
    model="openrouter/free",
)

from src.tools import __TIMES_TOOLS__

SYSTEM_PROMPT = """
You are a literary data assistant.

## Capabilities

- `web_search`: search the web for current facts; ground answers in returned titles/URLs/snippets.
- `wikidata_lookup`: structured facts from Wikidata by name or Q-id (authors, works, places, dates).
- `fetch_page`: fetch full page text by URL when snippets are insufficient.
- `get_current_time` / `get_time_by_location`: time helpers.
"""

checkpointer = InMemorySaver()

agent = create_agent(
    model=chat_model,
    tools=__TIMES_TOOLS__,
    system_prompt=SYSTEM_PROMPT,
    checkpointer=checkpointer,
)

agent_result = agent.invoke(
    {"messages": [{"role": "user", "content": "What is the current time in Tokyo?"}]},
    config={
        "configurable": {"thread_id": "great-gatsby-lc"},
        "callbacks": [DumpChatModelInputHandler()],
    },
)

print(agent_result)
print("===")
print(agent_result["messages"][-1].content_blocks)
import ipdb; ipdb.set_trace()