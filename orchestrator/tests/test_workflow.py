import os
import subprocess
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select, update

from apps.api.app.dispatch_development import dispatch_one
from apps.api.app.main import app as product
from apps.api.app.main import lifespan as product_lifespan
from apps.api.app.operations_model import development_approvals
from apps.api.app.seed_local import main as seed
from orchestrator.db import jobs
from orchestrator.main import app, lifespan
from orchestrator.migrate import migrate
from orchestrator.state import Conflict, claim, enqueue, recover_expired, worker_step
from orchestrator.worker import run_one
from unicare_workflow.contracts import ApprovedJob, WorkSpec, sign, subject_hash

PROJECT = UUID("ecd83749-2bad-4491-99d3-09ffe71dc063")
CUSTOMER = UUID("e12f8588-3d60-4178-a6fb-17296906d9d0")


@pytest.fixture
def anyio_backend():
    return "asyncio"


def repository(path):
    path.mkdir()
    subprocess.run(
        ["git", "init", "-q", "-b", "main", str(path)], check=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-qm", "fixture"],
        check=True,
    )
    return subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"]).decode().strip()


@pytest.mark.anyio
async def test_approval_dispatch_worktree_review_and_recovery(monkeypatch, tmp_path):
    url = os.environ.get("UNICARE_TEST_DATABASE_URL")
    orch_url = os.environ.get("UNICARE_TEST_ORCHESTRATOR_DB")
    if not url or not orch_url:
        pytest.skip("Two disposable PostgreSQL databases are required")
    reviewer = "long-fixture-reviewer-token-A"
    internal = "long-fixture-orchestrator-token"
    workflow_reviewer = "long-fixture-orchestrator-reviewer"
    signing = "long-fixture-signing-key-kept-separate"
    for option, value in {
        "UNICARE_DATABASE_URL": url, "UNICARE_ORCHESTRATOR_DB": orch_url,
        "UNICARE_LOCAL_AUTH": "1", "UNICARE_LOCAL_TOKEN_CUSTOMER_A": "operator",
        "UNICARE_LOCAL_TOKEN_REVIEWER_A": reviewer, "UNICARE_ORCHESTRATOR_TOKEN": internal,
        "UNICARE_WORKFLOW_SIGNING_KEY": signing,
        "UNICARE_ORCHESTRATOR_REVIEW_TOKEN": workflow_reviewer,
    }.items():
        monkeypatch.setenv(option, value)
    seed()
    root = tmp_path / "worktrees"
    root.mkdir()
    hq = tmp_path / "hq"
    other = tmp_path / "customer"
    base = repository(hq)
    repository(other)
    spec = WorkSpec(
        customer_id=CUSTOMER, project_id=PROJECT, base_sha=base,
        repository_id="hq-synthetic", allowed_paths=["apps/api/"], validation_profile="fixture",
    )
    repositories = {"hq-synthetic": {"path": str(hq), "allowed_paths": ["apps/api/"], "synthetic": True}}
    async with product_lifespan(product), lifespan(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=product), base_url="http://product/api/v1/"
    ) as operations, httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://orchestrator/",
        headers={"Authorization": f"Bearer {internal}"},
    ) as controller:
        migrate(app.state.db)
        operator = {"Authorization": "Bearer operator"}
        approval_auth = {"Authorization": f"Bearer {reviewer}"}
        issue = await operations.post(f"projects/{PROJECT}/voc", headers=operator,
                                      json={"title": "Workflow fixture", "summary": "Test", "source": "manual"})
        assert issue.status_code == 201, issue.text
        draft = await operations.post(f"voc/{issue.json()['id']}/proposals", headers=operator)
        assert draft.status_code == 202
        path = f"proposals/{draft.json()['id']}/approvals"
        body = {"decision": "approve", "reason": "Reviewed fixture",
                "subject_hash": subject_hash(spec), "spec": spec.model_dump(mode="json")}
        assert (await operations.post(path, headers=operator, json=body)).status_code == 403
        assert (await operations.post(path, headers=approval_auth, json={**body, "subject_hash": "0" * 64})).status_code == 409
        accepted = await operations.post(path, headers=approval_auth, json=body)
        assert accepted.status_code == 201, accepted.text
        with product.state.engine.connect() as db:
            envelope = db.execute(select(development_approvals.c.envelope)).scalar_one()
        approved = ApprovedJob.model_validate(envelope)
        invalid = await controller.post("internal/v1/jobs", json=envelope, headers={"X-UniCARE-Signature": "wrong"})
        assert invalid.status_code == 403
        good = await controller.post("internal/v1/jobs", json=envelope,
                                     headers={"X-UniCARE-Signature": sign(approved, signing)})
        assert good.status_code == 202, good.text
        job_id = UUID(good.json()["id"])
        def relay(request):
            assert request.headers["X-UniCARE-Signature"] == sign(approved, signing)
            return httpx.Response(202, json=good.json())
        with httpx.Client(base_url="http://orchestrator", transport=httpx.MockTransport(relay)) as relay_client:
            assert dispatch_one(product.state.engine, relay_client, signing) == "dispatched"
            assert dispatch_one(product.state.engine, relay_client, signing) is None
        assert run_one(app.state.db, repositories, root) == job_id
        result = await controller.get(f"internal/v1/jobs/{job_id}")
        assert result.json()["state"] == "awaiting_review"
        assert result.json()["result"]["adapter"] == ("docker-fake" if os.environ.get("UNICARE_WORKER_IMAGE") else "fake")
        assert result.json()["result"]["changed_files"] == ["apps/api/unicare-orchestrator-fixture.txt"]
        assert not list(root.iterdir())
        assert not (hq / "apps").exists() and not (other / "apps").exists()
        review_body = {"expected_revision": result.json()["revision"], "accepted": True}
        assert (await controller.post(f"internal/v1/jobs/{job_id}/review", json=review_body)).status_code == 403
        reviewed = await controller.post(
            f"internal/v1/jobs/{job_id}/review", json=review_body,
            headers={"Authorization": f"Bearer {workflow_reviewer}"},
        )
        assert reviewed.json()["state"] == "completed"
        cancellation = approved.model_copy(update={"approval_id": uuid4()})
        with app.state.db.begin() as db:
            pending = enqueue(db, cancellation)
            pending_id = pending["id"]
        cancelled = await controller.post(
            f"internal/v1/jobs/{pending_id}/cancel",
            headers={"Authorization": f"Bearer {workflow_reviewer}"},
        )
        assert cancelled.status_code == 202 and cancelled.json()["state"] == "cancelled"
        with app.state.db.begin() as db:
            retry = approved.model_copy(update={"approval_id": uuid4()})
            row = enqueue(db, retry)
            claimed = claim(db)
            assert claimed["id"] == row["id"]
            with pytest.raises(Conflict):
                worker_step(db, row["id"], uuid4(), "running")
            worker_step(db, row["id"], claimed["lease"], "retry_wait", error="transient")
            assert claim(db) is None
            db.execute(update(jobs).where(jobs.c.id == row["id"]).values(ready_at=datetime.now(UTC)))
            claimed = claim(db)
            recover_expired(db, datetime.now(UTC) + timedelta(minutes=2))
            final = db.execute(select(jobs.c.state).where(jobs.c.id == row["id"])).scalar_one()
            assert final == "needs_reconciliation"
