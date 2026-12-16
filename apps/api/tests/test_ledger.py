import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest

from apps.api.app.local_identity import CUSTOMER_A, CUSTOMER_B
from apps.api.app.main import app, lifespan
from apps.api.app.seed_ledger import main as seed

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api(monkeypatch):
    url = os.environ.get("UNICARE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PostgreSQL integration database not configured")
    monkeypatch.setenv("UNICARE_DATABASE_URL", url)
    monkeypatch.setenv("UNICARE_LOCAL_AUTH", "1")
    for role in ("CUSTOMER_A", "CUSTOMER_B", "ADMIN"):
        monkeypatch.setenv(f"UNICARE_LOCAL_TOKEN_{role}", role)
    seed()
    seed()
    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as client:
        async def call(method, path, role="CUSTOMER_A", **kwargs):
            return await client.request(method, path, headers={"Authorization": f"Bearer {role}"}, **kwargs)
        yield call


async def make_target(api, customer, role, version, observed_at=None):
    async def create(path, body):
        response = await api("POST", path, role, json=body)
        assert response.status_code == 201, response.text
        return response.json()["id"]
    key = uuid4().hex
    project = await create(f"customers/{customer}/projects", {"name": "P", "slug": key})
    environment = await create(f"projects/{project}/environments", {"name": "운영", "slug": key})
    asset = await create(f"environments/{environment}/assets", {"name": "S", "asset_key": key})
    component = await create(f"customers/{customer}/components", {"name": "JDK", "package_key": f"pkg:generic/{key}"})
    target = {"asset_id": asset, "component_id": component, "instance_key": "default"}
    if version:
        assert (await api("POST", f"assets/{asset}/versions", role, json={
            "component_id": component, "instance_key": "default", "kind": "installed", "raw_version": version,
            "source": "fixture", "observed_at": (observed_at or datetime.now(UTC)).isoformat(),
        })).status_code == 201
    return target


async def collect(api, path, role="CUSTOMER_A"):
    items, cursor = [], None
    while True:
        response = await api("GET", path, role, params={"limit": 2, **({"cursor": cursor} if cursor else {})})
        assert response.status_code == 200, response.text
        items += response.json()["items"]
        cursor = response.json()["next_cursor"]
        if not cursor:
            return items


async def current_version(api, target, role="CUSTOMER_A"):
    row = next(row for row in await collect(api, "ledger", role) if row["id"] == target["asset_id"])
    return row["components"][0]["versions"]


DONE = {"version": "21.0.13", "worker": "Fixture", "verification": "Started"}
WORK = {"version": "21.0.13", "worker": "Fixture"}
SEEN = {"version": "21.0.13", "verification": "java -version"}


async def register(api, target, advisory="CVE-T"):
    created = await api("POST", "actions", json={"advisory": advisory, "targets": [target]})
    assert created.status_code == 201, created.text
    return created.json()["ids"][0]


async def saved_action(api, id):
    return next(row for row in await collect(api, "actions") if row["id"] == id)


async def history(api, target):
    return [(row["before_version"], row["after_version"], row["action_id"])
            for row in await collect(api, "version-changes") if row["asset_id"] == target["asset_id"]]


async def observe(api, target, version, observed_at):
    response = await api("POST", f"assets/{target['asset_id']}/versions", json={
        "component_id": target["component_id"], "instance_key": "default", "kind": "installed",
        "raw_version": version, "source": "collector:fixture", "observed_at": observed_at.isoformat()})
    assert response.status_code == 201, response.text


async def test_version_changes_only_after_confirmation(api):
    # The collector clock is ahead, and the confirmed version must still win.
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10", datetime.now(UTC) + timedelta(minutes=4))
    action = await register(api, target)
    assert (await api("POST", "actions", json={"advisory": "CVE-T", "targets": [target]})).status_code == 409
    early = await api("POST", f"actions/{action}/verify", json=SEEN)
    assert early.status_code == 409 and early.json()["code"] == "work_not_finished"
    assert (await api("POST", f"actions/{action}/work", json={**WORK, "version": "21.0.10"})).status_code == 409

    worked = await api("POST", f"actions/{action}/work", json=WORK)
    assert worked.status_code == 200 and worked.json()["state"] == "verifying"
    assert await current_version(api, target) == ["21.0.10"]
    assert await history(api, target) == []

    results = await asyncio.gather(*(api("POST", f"actions/{action}/verify", json=SEEN) for _ in range(2)))
    assert sorted(result.status_code for result in results) == [200, 409]
    assert await current_version(api, target) == ["21.0.13"]
    assert await history(api, target) == [("21.0.10", "21.0.13", action)]
    saved = await saved_action(api, action)
    assert saved["state"] == "done" and saved["closed_at"]
    assert (await api("PATCH", f"actions/{action}/state", json={"state": "open", "note": "x"})).status_code == 409


async def test_mismatch_reopens_the_action_and_keeps_the_found_version(api):
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10")
    action = await register(api, target)
    for found, expected in (("21.0.10", []), ("21.0.11", [("21.0.10", "21.0.11", None)])):
        assert (await api("POST", f"actions/{action}/work", json=WORK)).status_code == 200
        result = await api("POST", f"actions/{action}/verify", json={**SEEN, "version": found})
        assert result.status_code == 200 and result.json()["state"] == "in_progress"
        assert found in result.json()["note"]
        assert await current_version(api, target) == [found]
        assert await history(api, target) == expected


async def test_collected_version_confirms_the_work(api):
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10", datetime.now(UTC) - timedelta(days=1))
    first, second = await register(api, target, "CVE-1"), await register(api, target, "CVE-2")
    before_work = datetime.now(UTC)
    for action in (first, second):
        assert (await api("POST", f"actions/{action}/work", json=WORK)).status_code == 200
    await observe(api, target, "21.0.13", before_work)
    assert (await saved_action(api, first))["state"] == "verifying"
    await observe(api, target, "Temurin 21.0.12", datetime.now(UTC))
    waiting = await saved_action(api, first)
    assert waiting["state"] == "verifying" and "Temurin 21.0.12" in waiting["note"]
    await observe(api, target, "Temurin 21.0.13", datetime.now(UTC))
    assert {(await saved_action(api, id))["state"] for id in (first, second)} == {"done"}
    changes = await history(api, target)
    assert len(changes) == 1 and changes[0][:2] == ("21.0.10", "Temurin 21.0.13")


async def test_direct_change_and_failed_bulk_registration(api):
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "9.0.71")
    body = {**target, **DONE, "version": "9.0.83", "reason": "정기 업데이트"}
    assert (await api("POST", "version-changes", json=body)).status_code == 201
    assert (await api("POST", "version-changes", json=body)).status_code == 409
    assert await current_version(api, target) == ["9.0.83"]

    unknown = await make_target(api, CUSTOMER_A, "CUSTOMER_A", None)
    rejected = await api("POST", "actions", json={"advisory": "CVE-BULK", "targets": [target, unknown]})
    assert rejected.status_code == 409 and rejected.json()["code"] == "installed_version_missing"
    assert not [row for row in await collect(api, "actions") if row["advisory"] == "CVE-BULK"]


async def test_customer_scope(api):
    other = await make_target(api, CUSTOMER_B, "CUSTOMER_B", "21.0.10")
    action = (await api("POST", "actions", "CUSTOMER_B", json={
        "advisory": "CVE-B", "targets": [other]})).json()["ids"][0]
    assert (await api("POST", "actions", json={"advisory": "CVE-X", "targets": [other]})).status_code == 404
    assert (await api("POST", f"actions/{action}/work", json=WORK)).status_code == 404
    assert (await api("POST", f"actions/{action}/verify", json=SEEN)).status_code == 404
    assert (await api("PATCH", f"actions/{action}/state", json={"state": "on_hold", "note": "x"})).status_code == 404
    assert (await api("POST", "version-changes", json={**other, **DONE, "reason": "x"})).status_code == 404
    for path in ("ledger", "actions", "version-changes"):
        assert {row["customer"] for row in await collect(api, path)} <= {"가상 고객 A"}
    assert {"가상 고객 A", "가상 고객 B"} <= {row["customer"] for row in await collect(api, "ledger", "ADMIN")}
    mixed = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "21.0.10")
    assert (await api("POST", "version-changes", "ADMIN", json={
        **other, "component_id": mixed["component_id"], **DONE, "reason": "x"})).status_code == 404
    held = await api("PATCH", f"actions/{action}/state", "CUSTOMER_B", json={"state": "on_hold", "note": "점검 대기"})
    assert held.status_code == 200 and held.json()["closed_at"] is None
