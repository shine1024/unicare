import json
from base64 import b64encode
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import insert, select

from apps.api.app import inventory_model as model
from apps.api.app.local_identity import CUSTOMER_A
from apps.api.app.main import app
from apps.api.tests.test_ledger import (  # noqa: F401
    anyio_backend, api, current_version, make_target, register, saved_action,
)

pytestmark = pytest.mark.anyio


async def test_installed_collector_reports_by_component_name(api):  # noqa: F811
    target = await make_target(api, CUSTOMER_A, "CUSTOMER_A", "Eclipse Temurin 21.0.10+7")
    action = await register(api, target)
    assert (await api("POST", f"actions/{action}/work", json={"version": "21.0.13.1+2", "worker": "Fixture"})).status_code == 200
    private, key_id = Ed25519PrivateKey.generate(), uuid4().hex
    with app.state.engine.begin() as db:
        asset = db.execute(select(model.assets).where(model.assets.c.id == UUID(target["asset_id"]))).one()
        db.execute(insert(model.collector_identities).values(
            key_id=key_id, customer_id=asset.customer_id, environment_id=asset.environment_id, asset_id=asset.id,
            public_key=private.public_key().public_bytes_raw(), mode="agent"))

    def signed(observations, **extra):
        raw = json.dumps({"snapshot_id": str(uuid4()), "observed_at": datetime.now(UTC).isoformat(), "mode": "agent",
                          "observations": observations, "probe_errors": ["Tomcat default: 경로 없음"], **extra}).encode()
        return {"schema_version": 1, "key_id": key_id, "payload_b64": b64encode(raw).decode(),
                "signature_b64": b64encode(private.sign(raw)).decode()}
    jdk = {"component_key": "pkg:generic/jdk", "component_name": "jdk", "instance_key": "default",
           "version_type": "installed", "raw_version": "Eclipse Temurin 21.0.13.1+2", "source": "collector: release"}
    elsewhere = signed([jdk], customer_id=str(uuid4()), environment_id=str(uuid4()), asset_id=str(uuid4()))
    assert (await api("POST", "inventory/snapshots", json=elsewhere)).status_code == 404
    assert (await api("POST", "inventory/snapshots", json=signed([jdk]))).status_code == 201
    assert await current_version(api, target) == ["Eclipse Temurin 21.0.13.1+2"]
    assert (await saved_action(api, action))["state"] == "done"
