from uuid import uuid4

import pytest

from apps.api.app.local_identity import CUSTOMER_A
from apps.api.tests.test_advisories import advisory
from apps.api.tests.test_ledger import (  # noqa: F401
    anyio_backend, api, collect, current_version, history, make_target, register, saved_action,
)

pytestmark = pytest.mark.anyio


@pytest.fixture
def agent(monkeypatch):
    monkeypatch.setenv("UNICARE_LOCAL_TOKEN_AGENT", "AGENT")


def draft(kind, payload):
    return {"kind": kind, "title": "Synthetic", "report": "Findings", "questions": ["Check"], "payload": payload}


async def test_agent_can_only_submit_drafts(api, agent):  # noqa: F811
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10")
    for method, path in (("POST", "actions"), ("POST", "advisories"), ("POST", "version-changes"),
                         ("POST", f"agent-drafts/{uuid4()}/approve"), ("PUT", f"agent-drafts/{uuid4()}"),
                         ("POST", f"agent-drafts/{uuid4()}/reject"), ("POST", "customers"),
                         ("POST", f"assets/{target['asset_id']}/versions")):
        assert (await api(method, path, "AGENT", json={})).status_code == 403, path
    assert (await api("GET", "ledger", "AGENT")).status_code == 200
    assert (await api("GET", "agent-drafts")).status_code == 403
    assert (await api("POST", "agent-drafts", json=draft("advisory", {}))).status_code == 403


async def test_advisory_is_listed_at_once_but_acted_on_after_approval(api, agent):  # noqa: F811
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10")
    code = f"CVE-{uuid4().hex}"
    submitted = await api("POST", "agent-drafts", "AGENT", json=draft("advisory", advisory(code, "JDK")))
    assert submitted.status_code == 201, submitted.text
    item = submitted.json()
    assert next(row for row in item["check"] if row["asset_id"] == target["asset_id"])["verdict"] == "affected"
    listed = next(row for row in (await api("GET", "advisories?limit=200", "ADMIN")).json()["items"] if row["code"] == code)
    assert listed["awaiting_review"]
    assert code not in {row["code"] for row in await collect(api, "advisories")}
    assert (await api("GET", f"advisories/{listed['id']}/check", "CUSTOMER_A")).status_code == 404
    early = await api("POST", "actions", "ADMIN", json={"advisory": code, "targets": [target]})
    assert early.status_code == 409 and early.json()["code"] == "review_pending"
    assert (await api("POST", "agent-drafts", "AGENT", json=draft("advisory", advisory(code, "JDK")))).status_code == 409

    path = f"agent-drafts/{item['id']}"
    edited = await api("PUT", path, "ADMIN", json={
        "subject_hash": item["subject_hash"], "payload": {**item["payload"], "remediation": "Corrected"}})
    assert edited.status_code == 200, edited.text
    body = {"targets": [target], "assignee": "Fixture"}
    stale = await api("POST", f"{path}/approve", "ADMIN", json={**body, "subject_hash": item["subject_hash"]})
    assert stale.status_code == 409 and stale.json()["code"] == "draft_changed"
    approval = {**body, "subject_hash": edited.json()["subject_hash"]}
    assert (await api("POST", f"{path}/approve", "ADMIN", json=approval)).status_code == 200
    assert (await api("POST", f"{path}/approve", "ADMIN", json=approval)).status_code == 409
    saved = next(row for row in await collect(api, "advisories") if row["code"] == code)
    assert saved["remediation"] == "Corrected" and not saved["awaiting_review"]
    assert [(row["asset_id"], row["state"], row["target_version"]) for row in await collect(api, "actions")
            if row["advisory"] == code] == [(target["asset_id"], "open", "21.0.13.1")]


async def test_result_drafts_follow_the_confirmation_rules(api, agent):  # noqa: F811
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10")
    action = await register(api, target)

    async def run(payload, kind="action_result"):
        item = await api("POST", "agent-drafts", "AGENT", json=draft(kind, payload))
        assert item.status_code == 201, item.text
        done = await api("POST", f"agent-drafts/{item.json()['id']}/approve", "ADMIN",
                         json={"subject_hash": item.json()["subject_hash"]})
        assert done.status_code == 200, done.text
        return done.json()["result"]
    work = {"action_id": action, "version": "21.0.13.1", "worker": "Fixture"}
    assert (await run(work))["state"] == "verifying"
    assert await current_version(api, target) == ["21.0.10"]
    assert (await run({**work, "version": "21.0.10", "verification": "Not restarted"}))["state"] == "in_progress"
    assert (await run({**work, "verification": "java -version"}))["state"] == "done"
    assert await current_version(api, target) == ["21.0.13.1"]
    await run({**target, "version": "21.0.14", "worker": "Fixture", "verification": "Started", "reason": "Patch"}, "version_change")
    assert await current_version(api, target) == ["21.0.14"]
    assert len(await history(api, target)) == 2
    assert (await api("POST", "agent-drafts", "AGENT", json=draft("action_result", work))).status_code == 409


async def test_rejection_is_returned_to_the_agent(api, agent):  # noqa: F811
    code = f"CVE-{uuid4().hex}"
    item = (await api("POST", "agent-drafts", "AGENT", json=draft("advisory", advisory(code, "JDK")))).json()
    assert (await api("POST", f"agent-drafts/{item['id']}/reject", "ADMIN", json={"note": "출처 보완"})).status_code == 200
    assert code not in {row["code"] for row in (await api("GET", "advisories?limit=200", "ADMIN")).json()["items"]}
    reviewed = (await api("GET", "agent-drafts?state=reviewed", "AGENT")).json()["items"]
    assert next(row for row in reviewed if row["id"] == item["id"])["review_note"] == "출처 보완"
    assert (await api("POST", "agent-drafts", "AGENT", json=draft("advisory", advisory(code, "JDK")))).status_code == 201


async def test_one_advisory_covers_related_codes(api, agent):  # noqa: F811
    first, second = f"CVE-{uuid4().hex}", f"CVE-{uuid4().hex}"
    grouped = {**advisory(first, "JDK"), "related_codes": [second]}
    item = (await api("POST", "agent-drafts", "AGENT", json=draft("advisory", grouped))).json()
    assert (await api("POST", f"agent-drafts/{item['id']}/approve", "ADMIN",
                      json={"subject_hash": item["subject_hash"]})).status_code == 200
    duplicate = await api("POST", "agent-drafts", "AGENT", json=draft("advisory", advisory(second, "JDK")))
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "advisory_exists"


async def test_watch_runs_are_recorded_by_the_agent(api, agent):  # noqa: F811
    body = {"since": "2026-12-13T00:00:00Z", "until": "2026-12-14T00:00:00Z", "components": ["JDK"],
            "unchecked": ["OS"], "errors": ["JDK: failed"]}
    assert (await api("POST", "watch-runs", json=body)).status_code == 403
    assert (await api("POST", "watch-runs", "AGENT", json=body)).status_code == 201
    assert (await api("GET", "watch-runs?limit=1", "ADMIN")).json()["items"][0]["errors"] == ["JDK: failed"]


def test_only_our_products_are_watched(monkeypatch):
    monkeypatch.syspath_prepend("scripts")
    from watch_vulnerabilities import PRODUCTS, concerns

    def relevant(component, vendor, product):
        return concerns([{"vendor": vendor, "product": product}], PRODUCTS[component][1])
    assert relevant("Tomcat", "Apache Software Foundation", "Apache Tomcat")
    assert not relevant("Tomcat", "Apache Software Foundation", "Apache Tomcat Native")
    assert relevant("Jenkins", "Jenkins Project", "Jenkins")
    assert not relevant("Jenkins", "Jenkins Project", "Jenkins Git Plugin")
    assert relevant("DB", "MariaDB", "server") and not relevant("DB", "mariadb-corporation", "mariadb-connector-j")
    assert relevant("JDK", "Oracle Corporation", "Oracle Java SE")
