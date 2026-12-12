import os
from datetime import date
from uuid import UUID

import httpx
import pytest

from apps.api.app.main import app, lifespan
from apps.api.app.operations_model import deliveries
from apps.api.app.risk_rules import RULES, evaluate
from apps.api.app.seed_local import main as seed
from sqlalchemy import select

PROJECT = UUID("ecd83749-2bad-4491-99d3-09ffe71dc063")


def test_rule_boundaries():
    cve, nvd, eos, compat = RULES
    now = date(2026, 12, 12)
    assert evaluate(cve, {"1.0.0"}, now)[0] == "affected"
    assert evaluate(cve, {"1.2.1"}, now)[0] == "clear"
    assert evaluate(cve, {"unknown"}, now)[0] == "unknown"
    assert evaluate(nvd, {"1.10"}, now)[0] == "affected"
    assert evaluate(eos, {"1.2.1"}, eos.end)[0] == "affected"
    assert evaluate(compat, {"1.2.1"}, now)[0] == "clear"
    assert evaluate(compat, {"2.0.0"}, now)[0] == "affected"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_scoped_operations(monkeypatch):
    url = os.environ.get("UNICARE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PostgreSQL integration database not configured")
    monkeypatch.setenv("UNICARE_DATABASE_URL", url)
    monkeypatch.setenv("UNICARE_LOCAL_AUTH", "1")
    for role in ("CUSTOMER_A", "CUSTOMER_B", "ADMIN"):
        monkeypatch.setenv(f"UNICARE_LOCAL_TOKEN_{role}", role)
    seed()
    access = lambda role: {"Authorization": f"Bearer {role}"}
    member = access("CUSTOMER_A")
    path = f"projects/{PROJECT}"
    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as client:
        assert (await client.get(f"{path}/contacts", headers=access("CUSTOMER_B"))).status_code == 404
        initial = await client.get(f"{path}/contacts", headers=member)
        saved = await client.put(f"{path}/contacts", headers={**member, "If-Match": initial.headers["ETag"]},
                                json={"rows": [{"name": "Fixture", "email": "fixture@example.invalid", "slack_id": "U123"}]})
        assert saved.status_code == 200, saved.text
        contact = saved.json()["rows"][0]["id"]
        payload = {"rows": [{"id": contact, "name": "Fixture", "email": "fixture@example.invalid", "slack_id": "U123",
                              "notify_email": True, "notify_slack": False}]}
        assert (await client.put(f"{path}/contacts", json=payload,
                                 headers={**member, "If-Match": '"old"'})).status_code == 412
        assert (await client.put(f"{path}/contacts", json=payload,
                                 headers={**member, "If-Match": saved.headers["ETag"]})).status_code == 422
        assert (await client.post(f"contacts/{contact}/verify-local", headers=access("ADMIN"))).status_code == 200
        verified = await client.get(f"{path}/contacts", headers=member)
        assert (await client.put(f"{path}/contacts", json=payload,
                                 headers={**member, "If-Match": verified.headers["ETag"]})).status_code == 200
        issue = await client.post(f"{path}/voc", headers=member,
                                  json={"title": "Synthetic issue", "summary": "Summary", "source": "manual"})
        assert issue.status_code == 201, issue.text
        issue_id = issue.json()["id"]
        assert (await client.patch(f"voc/{issue_id}/state", headers=member,
                                   json={"state": "resolved", "reason": "invalid jump"})).status_code == 409
        changed = await client.patch(f"voc/{issue_id}/state", headers=member,
                                     json={"state": "triaged", "reason": "Reviewed"})
        assert changed.status_code == 200, changed.text
        draft = await client.post(f"voc/{issue_id}/proposals", headers=member)
        assert draft.status_code == 202 and draft.json()["state"] == "awaiting_review"
        results = await client.post(f"{path}/risks/evaluate", headers=member)
        assert results.status_code == 200 and results.json()["created"] >= 2
        assert (await client.post(f"{path}/risks/evaluate", headers=member)).json()["created"] == 0
        first = await client.post(f"{path}/notifications/fake-drain", headers=member)
        second = await client.post(f"{path}/notifications/fake-drain", headers=member)
        assert first.json()["fake_delivered"] >= 1
        assert second.json()["fake_delivered"] == 0
        with app.state.engine.connect() as db:
            assert set(db.scalars(select(deliveries.c.channel).where(deliveries.c.project_id == PROJECT))) == {"email"}
