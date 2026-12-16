"""Find newly published vulnerabilities for the components we manage and have the agent draft them.

  python scripts/watch_vulnerabilities.py                 check since the last successful run, then run the agent
  python scripts/watch_vulnerabilities.py --days 7        look further back
  python scripts/watch_vulnerabilities.py --collect-only  list candidates without the agent or a record

Discovery is plain code so a model cannot skip an entry: NVD is searched by product name, then each
CVE's own record decides whether it is about our product. Only product names leave this machine.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import daily_summary
from unicare_agent import connect, context, pages

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".watch"
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"
CVE = "https://cveawg.mitre.org/api/cve/"
PAUSE = 6.5  # NVD allows five unauthenticated requests in thirty seconds.
OVERLAP = timedelta(days=2)  # Entries can appear in NVD later than their publication time.
# NVD tags products only after analysis, often weeks later, so the CVE record's vendor and product decide.
PRODUCTS = {
    "JDK": (["Oracle Java SE", "OpenJDK", "Eclipse Temurin"],
            r"\b(java se|openjdk|temurin|corretto|jdk)\b"),
    "Tomcat": (["Apache Tomcat"], r"^apache software foundation apache tomcat$"),
    "Jenkins": (["Jenkins"], r"^jenkins project jenkins$"),
    "DB": (["MariaDB"], r"^(mariadb\S*|mariadb foundation|mariadb corporation\S*) (mariadb|server|mariadb server)$"),
}
DOMAINS = ("tomcat.apache.org", "lists.apache.org", "www.jenkins.io", "www.oracle.com", "openjdk.org", "adoptium.net",
           "access.redhat.com", "mariadb.com", "mariadb.org", "jira.mariadb.org", "nvd.nist.gov", "www.cve.org",
           "www.cisa.gov", "docs.aws.amazon.com", "endoflife.date")


def get(client, url, **params):
    for attempt in range(4):
        response = client.get(url, params=params)
        if response.status_code not in {403, 429, 500, 502, 503, 504}:
            break
        time.sleep(PAUSE * (attempt + 1))
    response.raise_for_status()
    return response.json()


def search(client, keyword, since, until):
    start = 0
    while True:
        body = get(client, NVD, keywordSearch=keyword, keywordExactMatch="", startIndex=start, resultsPerPage=500,
                   pubStartDate=since.strftime("%Y-%m-%dT%H:%M:%S.000Z"), pubEndDate=until.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        time.sleep(PAUSE)
        yield from (item["cve"] for item in body["vulnerabilities"])
        start += body["resultsPerPage"]
        if start >= body["totalResults"]:
            return


def concerns(affected, pattern):
    return any(re.search(pattern, f"{item.get('vendor', '')} {item.get('product', '')}".strip(), re.I) for item in affected)


def collect(components, known, since, until):
    """Return candidates and the errors that make this check incomplete."""
    found, errors = {}, []
    with httpx.Client(timeout=60, headers={"User-Agent": "vulnerability-watch"}) as client:
        for component in components:
            keywords, pattern = PRODUCTS[component]
            entries = {}
            for keyword in keywords:
                try:
                    entries |= {cve["id"]: cve for cve in search(client, keyword, since, until)}
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    errors.append(f"{component}: NVD 조회 실패 ({type(exc).__name__})")
            for code, cve in entries.items():
                if code in known or code in found or cve.get("vulnStatus") == "Rejected":
                    continue
                try:
                    record = get(client, CVE + code)["containers"]["cna"]
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    errors.append(f"{component}: {code} 원본 조회 실패 ({type(exc).__name__})")
                    continue
                if concerns(record.get("affected", []), pattern):
                    found[code] = {
                        "code": code, "component": component, "published": cve["published"][:10],
                        "affected": [item for item in record["affected"] if concerns([item], pattern)],
                        "description": next(item["value"] for item in cve["descriptions"] if item["lang"] == "en"),
                        "references": [item["url"] for item in record.get("references", [])][:8],
                        "scores": [metric["cvssData"]["baseScore"] for metrics in cve.get("metrics", {}).values()
                                   for metric in metrics if "cvssData" in metric],
                    }
    return list(found.values()), errors


def run_agent(candidates):
    WORK.mkdir(exist_ok=True)
    for old in WORK.glob("*.json"):
        old.unlink()
    (WORK / "candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=1), encoding="utf-8")
    prompt = ("unicare-security 스킬의 '정기 점검' 절차를 .watch/candidates.json 전체에 적용해라. "
              "후보마다 제출했거나 제출하지 않은 이유를 마지막 보고에 빠짐없이 적어라.")
    # The run reads untrusted advisories, so it gets no general shell, search, or access to local secrets.
    allowed = ["Bash(.venv/bin/python scripts/unicare_agent.py context)",
               "Bash(.venv/bin/python scripts/unicare_agent.py submit .watch/*)",
               "Read(./.watch/**)", "Write(./.watch/**)", "Edit(./.watch/**)", "Skill(unicare-security)",
               *(f"WebFetch(domain:{domain})" for domain in DOMAINS)]
    env = {key: value for key, value in os.environ.items() if not key.startswith("CLAUDE") or key == "CLAUDE_CONFIG_DIR"}
    done = subprocess.run(
        ["claude", "-p", prompt, "--model", "sonnet", "--setting-sources", "project",
         "--permission-mode", "default", "--tools", "Bash,Read,Write,Edit,Skill,WebFetch",
         "--allowedTools", *allowed, "--disallowedTools", "Read(./.env)", "Read(./*.xlsx)", "Bash(*.env*)", "Bash(*.xlsx*)"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=3600, stdin=subprocess.DEVNULL,
    )
    if done.returncode:
        raise RuntimeError(f"에이전트 실행 실패 (종료 코드 {done.returncode}): {(done.stderr or done.stdout)[-300:]}")
    return done.stdout.strip()


def seen_codes(client):
    drafts = pages(client, "agent-drafts") + pages(client, "agent-drafts", state="reviewed")
    items = pages(client, "advisories") + [row["payload"] for row in drafts if row["kind"] == "advisory"]
    return {code for item in items for code in (item["code"], *item.get("related_codes", []))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int)
    parser.add_argument("--collect-only", action="store_true")
    options = parser.parse_args()
    until = datetime.now(UTC)
    with connect() as client:
        names = {item["name"] for row in context(client)["environments"] for item in row["components"]}
        components, unchecked = sorted(names & set(PRODUCTS)), sorted(names - set(PRODUCTS))
        known = seen_codes(client)
        runs = client.get("watch-runs", params={"limit": 200}).json()["items"]
    finished = [run for run in runs if not run["errors"]]
    last = finished[0] if finished else None
    known |= {code for run in finished for code in run["candidates"]}
    since = until - timedelta(days=options.days or 7)
    if last and not options.days:
        since = datetime.fromisoformat(last["until"]) - OVERLAP
    since = max(since, until - timedelta(days=119))  # NVD rejects ranges over 120 days.
    candidates, errors = collect(components, known, since, until)
    if options.collect_only:
        print(json.dumps({"candidates": candidates, "errors": errors, "unchecked": unchecked}, ensure_ascii=False, indent=1))
        return
    summary = None
    if candidates:
        try:
            summary = run_agent(candidates)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            errors.append(str(exc)[:500])
    codes = [item["code"] for item in candidates]
    with connect() as client:
        submitted = sorted(seen_codes(client) & set(codes))
        # The model must account for every candidate; a silent omission makes the check incomplete.
        if summary is not None:
            errors += [f"{code}: 에이전트가 판단을 남기지 않음" for code in codes
                       if code not in submitted and code not in summary]
        client.post("watch-runs", json={
            "since": since.isoformat(), "until": until.isoformat(), "components": components, "unchecked": unchecked,
            "candidates": codes, "submitted": submitted, "errors": errors[:100], "summary": summary and summary[:20000],
        }).raise_for_status()
    try:
        daily_summary.main()
    except (httpx.HTTPError, OSError, SystemExit) as exc:
        errors.append(f"슬랙 요약 실패 ({type(exc).__name__})")
    print(f"점검 {', '.join(components)} · 관련 {len(codes)}건 · 등록 {len(submitted)}건 · 오류 {len(errors)}건")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
