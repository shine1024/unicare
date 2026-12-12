import hashlib
import os
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select, update

from apps.api.app.main import app, lifespan
from apps.api.app.operations_model import deployment_targets, release_approvals
from apps.api.app.seed_local import main as seed

PROJECT = "ecd83749-2bad-4491-99d3-09ffe71dc063"
ENVIRONMENT = "50e6751d-816a-44e4-b5a5-a0951d22a477"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_synthetic_deployment_approval_failure_and_rollback(monkeypatch):
    url = os.environ.get("UNICARE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PostgreSQL integration database not configured")
    for key, value in {
        "UNICARE_DATABASE_URL": url, "UNICARE_LOCAL_AUTH": "1",
        "UNICARE_LOCAL_TOKEN_CUSTOMER_A": "fixture-operator",
        "UNICARE_LOCAL_TOKEN_RELEASE_REVIEWER_A": "long-release-reviewer-fixture",
        "UNICARE_LOCAL_TOKEN_REVIEWER_A": "long-development-reviewer-fixture",
    }.items():
        monkeypatch.setenv(key, value)
    seed()
    endpoint = f"environments/{ENVIRONMENT}/synthetic-deployments"
    reviewer = {"Authorization": "Bearer long-release-reviewer-fixture"}
    developer = {"Authorization": "Bearer long-development-reviewer-fixture"}
    operator = {"Authorization": "Bearer fixture-operator"}
    async with lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/", headers=operator,
    ) as api:
        async def release(digit):
            raw = f"release fixture {digit}".encode()
            response = await api.post(f"projects/{PROJECT}/synthetic-releases", json={
                "commit_sha": digit * 40, "artifact_b64": b64encode(raw).decode(),
                "digest": hashlib.sha256(raw).hexdigest(),
            })
            assert response.status_code == 201, response.text
            return response.json()

        async def approve(release, mode, headers):
            subject = await api.get(f"releases/{release['id']}/approval-subject",
                                    params={"environment_id": ENVIRONMENT, "mode": mode})
            return await api.post(f"releases/{release['id']}/approvals", headers=headers, json={
                "environment_id": ENVIRONMENT, "mode": mode, "reason": "Rehearsal",
                "subject_hash": subject.json()["subject_hash"],
            })

        async def apply(release, approval, **args):
            return await api.post(endpoint, json={
                "approval_id": approval.json()["approval_id"], "digest": release["digest"], **args,
            })

        first, second, third = await release("1"), await release("2"), await release("3")
        assert (await approve(first, "deploy", developer)).status_code == 403
        approval_first = await approve(first, "deploy", reviewer)
        assert approval_first.status_code == 201, approval_first.text
        assert (await apply(second, approval_first)).status_code == 409
        applied = await apply(first, approval_first)
        assert applied.json()["state"] == "applied"
        assert (await apply(first, approval_first)).json()["id"] == applied.json()["id"]
        assert (await apply(second, await approve(second, "deploy", reviewer))).json()["state"] == "applied"
        failed = await apply(third, await approve(third, "deploy", reviewer), simulate_failure=True)
        assert failed.json()["state"] == "restored" and failed.json()["previous_release_id"] == second["id"]
        assert (await apply(first, await approve(first, "rollback", reviewer))).json()["state"] == "applied"
        expired = await approve(second, "deploy", reviewer)
        with app.state.engine.begin() as db:
            db.execute(update(release_approvals).where(
                release_approvals.c.id == UUID(expired.json()["approval_id"]),
            ).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
            assert str(db.scalar(select(deployment_targets.c.release_id))) == first["id"]
        assert (await apply(second, expired)).status_code == 409

        listed = await api.get(f"projects/{PROJECT}/synthetic-releases")
        assert listed.status_code == 200
        assert len(listed.json()["items"]) == 3
        assert all("artifact" not in candidate for candidate in listed.json()["items"])
        history = await api.get(f"projects/{PROJECT}/synthetic-deployments")
        assert [entry["state"] for entry in history.json()["items"]] == ["applied", "restored", "applied", "applied"]
