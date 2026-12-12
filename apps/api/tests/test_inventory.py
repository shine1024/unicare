"""Run with UNICARE_TEST_DATABASE_URL set to a migrated disposable database."""

import os

import httpx
import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError
from uuid import UUID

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
        data = {"name": "Inventory Test", "slug": "inventory-test"}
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
        await create(
            f"customers/{CUSTOMER_A}/components",
            {"name": "Synthetic package", "package_key": "pkg:generic/example"}, "CUSTOMER_A",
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
