"""Run with UNICARE_TEST_DATABASE_URL set to a migrated disposable database."""

import os
import json
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import httpx
import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from apps.api.app import inventory_model as model
from apps.api.app.local_identity import CUSTOMER_A, CUSTOMER_B
from apps.api.app.main import app, lifespan
from apps.api.app.seed_local import main as seed

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def test_inventory_scope_and_constraints(monkeypatch):
    url = os.environ.get("UNICARE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PostgreSQL integration database not configured")
    monkeypatch.setenv("UNICARE_DATABASE_URL", url)
    monkeypatch.setenv("UNICARE_LOCAL_AUTH", "1")
    for role in ("CUSTOMER_A", "CUSTOMER_B", "ADMIN"):
        monkeypatch.setenv(f"UNICARE_LOCAL_TOKEN_{role}", f"test-inventory-{role}")
    seed()

    def credentials(role):
        return {"Authorization": f"Bearer test-inventory-{role}"}

    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/"
    ) as client:
        async def create(path, body, role):
            response = await client.post(path, json=body, headers=credentials(role))
            assert response.status_code == 201, response.text
            return response.json()["id"]

        assert (await client.get("customers")).status_code == 401
        a_customers = await client.get("customers", headers=credentials("CUSTOMER_A"))
        assert [item["id"] for item in a_customers.json()["items"]] == [str(CUSTOMER_A)]
        first = await client.get("customers?limit=1", headers=credentials("ADMIN"))
        assert first.json()["next_cursor"]
        second = await client.get(
            "customers", params={"limit": 1, "cursor": first.json()["next_cursor"]},
            headers=credentials("ADMIN"),
        )
        assert first.json()["items"][0]["id"] != second.json()["items"][0]["id"]
        assert (await client.post(
            "customers", headers=credentials("CUSTOMER_A"), json={"name": "C", "slug": "c"},
        )).status_code == 403
        data = {"name": "Inventory Test", "slug": f"inventory-test-{uuid4().hex}"}
        project_a = await create(f"customers/{CUSTOMER_A}/projects", data, "CUSTOMER_A")
        project_b = await create(f"customers/{CUSTOMER_B}/projects", data, "CUSTOMER_B")
        a = credentials("CUSTOMER_A")
        assert (await client.get(f"projects/{project_b}/environments", headers=a)).status_code == 404
        assert (await client.post(
            f"customers/{CUSTOMER_A}/projects", json=data, headers=a,
        )).status_code == 409
        env_a = await create(f"projects/{project_a}/environments", data, "CUSTOMER_A")
        env_b = await create(f"projects/{project_b}/environments", data, "CUSTOMER_B")
        service = await create(f"environments/{env_a}/services", data, "CUSTOMER_A")
        asset_a = await create(
            f"environments/{env_a}/assets", {"name": "A", "asset_key": "a"}, "CUSTOMER_A",
        )
        asset_b = await create(
            f"environments/{env_b}/assets", {"name": "B", "asset_key": "b"}, "CUSTOMER_B",
        )
        component = await create(
            f"customers/{CUSTOMER_A}/components",
            {"name": "Synthetic package", "package_key": f"pkg:generic/example-{uuid4().hex}"}, "CUSTOMER_A",
        )
        for _ in range(2):
            assert (await client.put(f"services/{service}/assets/{asset_a}", headers=a)).status_code == 204
        assert (await client.put(
            f"services/{service}/assets/{asset_b}", headers=credentials("ADMIN"),
        )).status_code == 404
        with pytest.raises(IntegrityError) as foreign_key_error, app.state.engine.begin() as db:
            db.execute(insert(model.service_assets).values(
                customer_id=CUSTOMER_A, environment_id=UUID(env_a),
                service_id=UUID(service), asset_id=UUID(asset_b),
            ))
        assert foreign_key_error.value.orig.sqlstate == "23503"
        attached = await client.get(f"services/{service}/assets", headers=a)
        assert [item["id"] for item in attached.json()["items"]] == [asset_a]
        assert (await client.get(f"services/{service}/assets", headers=credentials("CUSTOMER_B"))).status_code == 404

        version_path = f"assets/{asset_a}/versions"
        now = datetime.now(UTC)
        base = {"component_id": component, "instance_key": "fixture", "source": "fixture:source"}

        async def add(kind, value, observed_at):
            return await client.post(version_path, headers=a, json={
                **base, "kind": kind, "raw_version": value,
                "observed_at": observed_at.isoformat(),
            })

        assert (await add("installed", "1.2.0", now)).status_code == 201
        assert (await add("installed", "1.2.0", now)).status_code == 200
        assert (await add("installed", "0.9.0", now - timedelta(hours=1))).status_code == 201
        assert (await add("running", "1.2.0", now)).status_code == 201
        assert (await add("running", "1.3.0", now)).status_code == 201
        assert (await add("standard", "1.4.0", now - timedelta(days=9))).status_code == 201
        response = await client.get(version_path, headers=a)
        assert response.status_code == 200, response.text
        versions = response.json()["items"][0]["installations"][0]["versions"]
        assert len(versions) == 6
        assert versions["installed"]["evidence"][0]["raw_version"] == "1.2.0"
        assert len(versions["installed"]["evidence"]) == 1
        history = await client.get(f"{version_path}/history", headers=a, params={
            "component_id": component, "instance_key": "fixture", "type": "installed",
        })
        assert history.status_code == 200
        assert [entry["raw_version"] for entry in history.json()["items"]] == ["1.2.0", "0.9.0"]
        assert versions["running"]["state"] == "conflicting"
        assert versions["standard"]["state"] == "stale"
        assert versions["deployed"]["state"] == "missing"
        assert (await client.get(version_path, headers=credentials("CUSTOMER_B"))).status_code == 404

        private = Ed25519PrivateKey.generate()
        key_id = uuid4().hex
        with app.state.engine.begin() as db:
            db.execute(insert(model.collector_identities).values(
                key_id=key_id, customer_id=CUSTOMER_A, environment_id=UUID(env_a),
                asset_id=UUID(asset_a), public_key=private.public_key().public_bytes_raw(),
                mode="collector",
            ))

        payload = {
            "snapshot_id": str(uuid4()), "customer_id": str(CUSTOMER_A),
            "environment_id": env_a, "asset_id": asset_a, "observed_at": now.isoformat(),
            "mode": "collector", "observations": [{
                "component_key": f"pkg:generic/snapshot-{uuid4().hex}",
                "instance_key": "fixture", "version_type": "installed",
                "raw_version": "1.0.0", "source": "fixture:offline",
            }], "probe_errors": [],
        }
        endpoint = "inventory/snapshots"

        def signed(values):
            raw = json.dumps(values).encode()
            return {
                "schema_version": 1, "key_id": key_id,
                "payload_b64": b64encode(raw).decode(),
                "signature_b64": b64encode(private.sign(raw)).decode(),
            }

        valid = signed(payload)
        assert (await client.post(endpoint, json=valid)).status_code == 401
        assert (await client.post(endpoint, json=valid, headers=credentials("CUSTOMER_B"))).status_code == 404
        assert (await client.post(endpoint, json={**valid, "signature_b64": "AA=="}, headers=a)).status_code == 403
        assert (await client.post(endpoint, json=signed({**payload, "mode": "agent"}))).status_code == 403
        assert (await client.post(endpoint, json=valid, headers=a)).status_code == 201
        assert (await client.post(endpoint, json=valid, headers=a)).status_code == 200
        assert (await client.post(endpoint, json=signed({**payload, "probe_errors": ["partial"]}), headers=a)).status_code == 409
        assert (await client.post(endpoint, content=b"0" * 1_000_001, headers=a)).status_code == 413
        with app.state.engine.begin() as db:
            db.execute(model.collector_identities.update().where(
                model.collector_identities.c.key_id == key_id
            ).values(revoked_at=now))
        assert (await client.post(endpoint, json=valid, headers=a)).status_code == 403
