"""Normalize recorded provider events without invoking a provider."""

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    state: str
    summary: str


def codex_jsonl(stream: str, limit: int = 1000) -> ProviderResult:
    summary, state = "", None
    for line in stream.splitlines():
        event = json.loads(line)
        category = event.get("type")
        if category == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message":
                summary = str(item.get("text", ""))
        elif category in {"turn.failed", "error"}:
            state = "failed"
        elif category == "turn.completed" and state != "failed":
            state = "completed"
    return ProviderResult("codex", state or "incomplete", summary[:limit])


def claude_json(payload: str, limit: int = 1000) -> ProviderResult:
    event = json.loads(payload)
    if event.get("type") != "result":
        return ProviderResult("claude", "incomplete", "")
    if event.get("is_error") is not False or event.get("subtype") != "success":
        return ProviderResult("claude", "failed", "")
    return ProviderResult("claude", "completed", str(event.get("result", ""))[:limit])
