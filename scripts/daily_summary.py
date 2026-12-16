"""Post the morning summary to Slack, or print it when no webhook is configured.

  python scripts/daily_summary.py            send (prints only when SLACK_WEBHOOK_URL is unset)
  python scripts/daily_summary.py --print    print without sending

Slack keeps messages outside this PC, so the summary carries product names, CVE numbers,
severity and counts only: no customer, service or environment names.
"""

import os
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
from dotenv import dotenv_values
from unicare_agent import REVIEW_URL, connect, pages

KEY = "SLACK_WEBHOOK_URL"


def build():
    with connect() as client:
        drafts = pages(client, "agent-drafts")
        actions = [row for row in pages(client, "actions") if not row["closed_at"]]
        runs = client.get("watch-runs", params={"limit": 1}).json()["items"]
    today, now = date.today().isoformat(), datetime.now(UTC)
    overdue = sum(1 for row in actions if row["due_on"] and row["due_on"] < today)
    verifying = sum(1 for row in actions if row["state"] == "verifying")
    lines = [f"*UniCARE 보안 요약* ({today})"]
    run = runs[0] if runs else None
    if run is None or now - datetime.fromisoformat(run["created_at"]) > timedelta(hours=36):
        lines.append(":warning: 자동 점검이 하루 넘게 실행되지 않았습니다.")
    elif run["errors"]:
        lines.append(f":warning: 점검이 끝까지 되지 않았습니다 (오류 {len(run['errors'])}건). 다음 점검에서 다시 확인합니다.")
    else:
        lines.append(f"점검 완료: 관련 취약점 {len(run['candidates'])}건 새로 확인")
    if drafts:
        lines.append(f"\n*검토 대기 {len(drafts)}건*")
        for draft in sorted(drafts, key=lambda row: -affected(row))[:5]:
            lines.append("• " + describe(draft))
        if len(drafts) > 5:
            lines.append(f"• 외 {len(drafts) - 5}건")
    todo = [(label, count) for label, count in (
        ("예정일 지난 조치", overdue), ("작업 후 실제 버전 확인이 남은 조치", verifying)) if count]
    if todo:
        lines.append("\n" + " · ".join(f"{label} {count}건" for label, count in todo))
    if not drafts and not todo:
        lines.append("처리할 일이 없습니다.")
    lines.append(f"\n<{REVIEW_URL}|대시보드 열기>")
    return "\n".join(lines)


def affected(draft):
    return sum(1 for row in draft.get("check") or [] if row["verdict"] == "affected")


def describe(draft):
    if draft["kind"] != "advisory":
        return {"action_result": "조치 결과 확인", "version_change": "버전 변경 확인"}[draft["kind"]]
    payload, check = draft["payload"], draft.get("check") or []
    related = len(payload.get("related_codes") or [])
    counts = {verdict: sum(1 for row in check if row["verdict"] == verdict) for verdict in ("affected", "unknown")}
    severity = f" ({payload['severity'].splitlines()[0]})" if payload.get("severity") else ""
    return (f"{payload['component']} {payload['code']}{f' 외 {related}건' if related else ''}{severity}"
            f" — 대상 {counts['affected']}곳" + (f", 확인 필요 {counts['unknown']}곳" if counts["unknown"] else ""))


def main():
    text = build()
    webhook = os.environ.get(KEY) or dotenv_values(Path(__file__).resolve().parents[1] / ".env").get(KEY)
    if "--print" in sys.argv or not webhook:
        print(text if webhook or "--print" in sys.argv else f"[슬랙 미설정: 출력만 합니다]\n{text}")
        return
    if not webhook.startswith("https://hooks.slack.com/"):
        raise SystemExit("SLACK_WEBHOOK_URL은 https://hooks.slack.com/ 주소여야 합니다.")
    httpx.post(webhook, json={"text": text}, timeout=15).raise_for_status()
    print("슬랙으로 보냈습니다.")


if __name__ == "__main__":
    main()
