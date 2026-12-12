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
from orchestrator.isolation import validate_python
from orchestrator.worker import verification_digest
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
    provider = os.environ.get("UNICARE_TEST_PROVIDER")
    code_change = os.environ.get("UNICARE_TEST_PYTHON_CHANGE") == "1"
    source = "def normalize_percent(value):\n    return max(0, value)\n"
    relative = "apps/api/percent.py"
    verification = {"function": "normalize_percent", "cases": [
        {"args": [-5], "result": 0}, {"args": [47], "result": 47},
        {"args": [100], "result": 100}, {"args": [155], "result": 100},
    ]}
    if code_change:
        assert provider == "codex"
        assert validate_python(os.environ["UNICARE_WORKER_IMAGE"], source, verification)["passed"] == 3
        (hq / relative).parent.mkdir(parents=True)
        (hq / relative).write_text(source, encoding="utf-8")
        subprocess.run(["git", "-C", str(hq), "add", relative], check=True)
        subprocess.run(["git", "-C", str(hq), "-c", "user.name=Fixture",
                        "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null", "commit", "-qm", "Synthetic source"],
                       check=True)
        base = subprocess.check_output(["git", "-C", str(hq), "rev-parse", "HEAD"]).decode().strip()
    spec = WorkSpec(
        customer_id=CUSTOMER, project_id=PROJECT, base_sha=base,
        repository_id="hq-synthetic", allowed_paths=["apps/api/"],
        validation_profile="python_change" if code_change else "maintenance_note" if provider else "fixture",
        provider=provider,
        python_change={
            "path": relative, "task": "Clamp normalize_percent(value) to 0 through 100 inclusive.",
            "verification_sha256": verification_digest(verification),
        } if code_change else None,
    )
    bare = tmp_path / "local-publish.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    repositories = {"hq-synthetic": {"path": str(hq), "allowed_paths": ["apps/api/"], "synthetic": True, "publication_path": str(bare), "enabled_providers": [provider] if provider else []}}
    if code_change:
        repositories["hq-synthetic"]["shared_python_files"] = {relative: verification}
    import json
    config = tmp_path / "repositories.json"
    config.write_text(json.dumps(repositories))
    monkeypatch.setenv("UNICARE_ORCHESTRATOR_REPOSITORIES", str(config))
    monkeypatch.setenv("UNICARE_ORCHESTRATOR_WORKDIR", str(root))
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
        run_path = f"internal/v1/jobs/{job_id}/run"
        run_headers = {"Authorization": f"Bearer {workflow_reviewer}"}
        assert (await controller.post(run_path)).status_code == 403
        executed = await controller.post(run_path, headers=run_headers)
        assert executed.status_code == 200 and executed.json()["id"] == str(job_id)
        result = await controller.get(f"internal/v1/jobs/{job_id}")
        assert result.json()["state"] == "awaiting_review"
        assert result.json()["result"]["adapter"] == (provider or ("docker-fake" if os.environ.get("UNICARE_WORKER_IMAGE") else "fake"))
        output = "unicare-maintenance-note.txt" if provider else "unicare-orchestrator-fixture.txt"
        assert result.json()["result"]["changed_files"] == ([relative] if code_change else [f"apps/api/{output}"])
        if code_change:
            assert result.json()["result"]["test_report"] == {"passed": 4, "total": 4}
            assert (hq / relative).read_text(encoding="utf-8") == source
        else:
            assert not (hq / "apps").exists()
        assert not list(root.iterdir()) and not (other / "apps").exists()
        review_body = {"expected_revision": result.json()["revision"], "accepted": True}
        assert (await controller.post(f"internal/v1/jobs/{job_id}/review", json=review_body)).status_code == 403
        reviewed = await controller.post(
            f"internal/v1/jobs/{job_id}/review", json=review_body,
            headers={"Authorization": f"Bearer {workflow_reviewer}"},
        )
        assert reviewed.json()["state"] == "completed"
        publish_path = f"internal/v1/jobs/{job_id}/publish-local?expected_revision={reviewed.json()['revision']}"
        headers = {"Authorization": f"Bearer {workflow_reviewer}"}
        published = await controller.post(publish_path, headers=headers)
        assert published.status_code == 200, published.text
        result = published.json()["result"]["publication"]
        assert published.json()["state"] == "published"
        assert result["branch"].startswith("unicare-review/")
        assert len(result["archive_sha256"]) == 64
        repeated = await controller.post(publish_path, headers=headers)
        assert repeated.json() == published.json()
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
