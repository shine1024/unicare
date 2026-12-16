"""Agent access to UniCARE: read the ledger and submit drafts for review.

  python scripts/unicare_agent.py context              current versions, open actions, known advisories, reviews
  python scripts/unicare_agent.py submit <draft.json>  submit one draft ('-' reads standard input)
"""

import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

KEY = "UNICARE_LOCAL_TOKEN_AGENT"
REVIEW_URL = "http://127.0.0.1:5173/#overview"


def pages(client, path, **params):
    items, cursor = [], None
    while True:
        response = client.get(path, params={"limit": 200, **params, **({"cursor": cursor} if cursor else {})})
        response.raise_for_status()
        body = response.json()
        items += body["items"]
        cursor = body["next_cursor"]
        if not cursor:
            return items


def pick(row, *names):
    return {name: row[name] for name in names if row.get(name) not in (None, "", [])}


def context(client):
    return {
        "environments": [{
            **pick(row, "asset_key", "project", "environment", "internal", "note"), "asset_id": row["id"],
            "components": [pick(item, "name", "versions", "component_id", "instance_key") for item in row["components"]],
        } for row in pages(client, "ledger")],
        "open_actions": [pick(row, "id", "asset_key", "project", "environment", "component", "advisory", "state",
                              "before_version", "target_version", "applied_version", "assignee", "due_on", "note")
                         for row in pages(client, "actions") if not row["closed_at"]],
        "advisories": [pick(row, "code", "related_codes", "component", "received_on") for row in pages(client, "advisories")],
        "pending_drafts": [pick(row, "id", "kind", "title") for row in pages(client, "agent-drafts")],
        "recent_reviews": [pick(row, "kind", "title", "state", "review_note")
                           for row in client.get("agent-drafts", params={"state": "reviewed", "limit": 20}).json()["items"]],
    }


def submit(client, source):
    body = json.loads(sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8"))
    response = client.post("agent-drafts", json=body)
    if response.is_error:
        raise SystemExit(f"거절됨 ({response.status_code}): {response.json().get('code')}")
    draft = response.json()
    result = {"draft_id": draft["id"], "review_url": REVIEW_URL}
    if "check" in draft:
        result["check"] = [pick(row, "verdict", "asset_key", "project", "environment", "versions", "reason")
                           for row in draft["check"]]
    return result


def connect():
    token = os.environ.get(KEY) or dotenv_values(Path(__file__).resolve().parents[1] / ".env").get(KEY)
    if not token:
        raise SystemExit("에이전트 토큰이 없습니다. scripts/run-poc.sh를 먼저 실행하세요.")
    return httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", timeout=15,
                        headers={"Authorization": f"Bearer {token}"})


def main():
    with connect() as client:
        match sys.argv[1:]:
            case ["context"]:
                result = context(client)
            case ["submit", source]:
                result = submit(client, source)
            case _:
                raise SystemExit(__doc__)
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
