import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from secrets import compare_digest
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from unicare_workflow.contracts import ApprovedJob, verify

from .db import audit, attempts, engine, jobs
from .state import Conflict, cancel, current, enqueue, state_change


@asynccontextmanager
async def lifespan(app):
    app.state.db = engine()
    try:
        yield
    finally:
        app.state.db.dispose()


app = FastAPI(title="UniCARE Orchestrator", lifespan=lifespan)


def authenticate(authorization: str = Header("")):
    token = os.environ.get("UNICARE_ORCHESTRATOR_TOKEN", "")
    if len(token) < 24 or not compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, detail="Invalid internal credentials")


def authenticate_reviewer(authorization: str = Header("")):
    token = os.environ.get("UNICARE_ORCHESTRATOR_REVIEW_TOKEN", "")
    relay = os.environ.get("UNICARE_ORCHESTRATOR_TOKEN", "")
    if len(token) < 24 or token == relay or not compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(403, detail="Review credentials required")


def connection(request: Request):
    with request.app.state.db.begin() as db:
        yield db


def public(row):
    return {key: row[key] for key in ("id", "state", "revision", "attempt", "result", "error")}


@app.post("/internal/v1/jobs", status_code=202, dependencies=[Depends(authenticate)])
def submit(job: ApprovedJob, x_unicare_signature: str = Header(""), db=Depends(connection)):
    key = os.environ.get("UNICARE_WORKFLOW_SIGNING_KEY", "")
    if len(key) < 32 or not verify(job, x_unicare_signature, key, datetime.now(UTC)):
        raise HTTPException(403, detail="Approval signature, expiry or digest is invalid")
    try:
        return public(enqueue(db, job))
    except Conflict as exc:
        raise HTTPException(409, detail=str(exc)) from exc


@app.get("/internal/v1/jobs/{id}", dependencies=[Depends(authenticate)])
def status(id: UUID, db=Depends(connection)):
    row = db.execute(select(jobs).where(jobs.c.id == id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, detail="Job not found")
    history = db.execute(select(attempts).where(attempts.c.job_id == id).order_by(attempts.c.number)).mappings()
    events = db.execute(select(audit).where(audit.c.job_id == id).order_by(audit.c.revision)).mappings()
    return {**public(row), "attempts": [dict(a) for a in history], "events": [dict(e) for e in events]}


@app.post("/internal/v1/jobs/{id}/cancel", status_code=202, dependencies=[Depends(authenticate_reviewer)])
def request_cancel(id: UUID, db=Depends(connection)):
    row = current(db, id)
    if row is None:
        raise HTTPException(404, detail="Job not found")
    try:
        return public(cancel(db, row))
    except Conflict as exc:
        raise HTTPException(409, detail=str(exc)) from exc


class Review(BaseModel):
    expected_revision: int
    accepted: bool


@app.post("/internal/v1/jobs/{id}/review", dependencies=[Depends(authenticate_reviewer)])
def review(id: UUID, body: Review, db=Depends(connection)):
    row = current(db, id)
    if row is None:
        raise HTTPException(404, detail="Job not found")
    if row["state"] != "awaiting_review" or row["revision"] != body.expected_revision:
        raise HTTPException(409, detail="Job is not awaiting this review revision")
    return public(state_change(db, row, "completed" if body.accepted else "rejected", "reviewer"))


@app.post("/internal/v1/jobs/{id}/publish-local", dependencies=[Depends(authenticate_reviewer)])
def publish_local(id: UUID, expected_revision: int, db=Depends(connection)):
    import json
    import subprocess
    from pathlib import Path

    from .publication import publish
    from .worker import PolicyError

    row = current(db, id)
    if row is None:
        raise HTTPException(404, detail="Job not found")
    if row["state"] == "published" and row["revision"] in {expected_revision, expected_revision + 1}:
        return public(row)
    if row["state"] != "completed" or row["revision"] != expected_revision:
        raise HTTPException(409, detail="Job has not passed this review revision")
    try:
        workdir = Path(os.environ["UNICARE_ORCHESTRATOR_WORKDIR"]).resolve(strict=True)
        config = Path(os.environ["UNICARE_ORCHESTRATOR_REPOSITORIES"])
        published = publish(row, json.loads(config.read_text(encoding="utf-8")), workdir)
    except PolicyError as exc:
        raise HTTPException(409, detail="Publication violates repository policy") from exc
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, detail="Local publication unavailable") from exc
    return public(state_change(db, row, "published", "reviewer", result={**row["result"], "publication": published}))


@app.post("/internal/v1/jobs/{id}/open-draft-pr", dependencies=[Depends(authenticate_reviewer)])
def draft_pr(id: UUID, expected_revision: int, db=Depends(connection)):
    import json
    from pathlib import Path

    import httpx

    from unicare_workflow.contracts import ApprovedJob

    from .github_review import ReviewUnavailable, open_draft

    if os.environ.get("UNICARE_ENABLE_GITHUB_PUBLICATION") != "1":
        raise HTTPException(403, detail="GitHub publication is disabled")
    row = current(db, id)
    if row is None:
        raise HTTPException(404, detail="Job not found")
    if row["state"] == "pr_opened" and row["revision"] in {expected_revision, expected_revision + 1}:
        return public(row)
    if row["state"] != "published" or row["revision"] != expected_revision:
        raise HTTPException(409, detail="Job has not published this review revision")
    try:
        job = ApprovedJob.model_validate(row["envelope"])
        config = Path(os.environ["UNICARE_ORCHESTRATOR_REPOSITORIES"])
        repo = json.loads(config.read_text(encoding="utf-8"))[job.spec.repository_id]["github_repository"]
        token = os.environ["UNICARE_GITHUB_REVIEW_TOKEN"]
        with httpx.Client(
            base_url="https://api.github.com", trust_env=False, timeout=5,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        ) as client:
            result = open_draft(client, repo, row["result"]["publication"])
    except ReviewUnavailable as exc:
        raise HTTPException(409, detail="Reviewed branch not ready on the configured repository") from exc
    except (httpx.HTTPError, ValueError, OSError, KeyError, TypeError) as exc:
        raise HTTPException(503, detail="GitHub review unavailable") from exc
    return public(state_change(db, row, "pr_opened", "reviewer", result={**row["result"], "pull_request": result}))


@app.post("/internal/v1/jobs/{id}/run", dependencies=[Depends(authenticate_reviewer)])
def run_approved_job(id: UUID, request: Request):
    import json
    from pathlib import Path

    from .worker import run_one

    db = request.app.state.db
    try:
        root = Path(os.environ["UNICARE_ORCHESTRATOR_WORKDIR"]).resolve(strict=True)
        policy = Path(os.environ["UNICARE_ORCHESTRATOR_REPOSITORIES"]).read_text(encoding="utf-8")
        repositories = json.loads(policy)
    except (KeyError, OSError, ValueError) as exc:
        raise HTTPException(503, detail="Worker configuration unavailable") from exc
    run_one(db, repositories, root, job_id=id)
    with db.connect() as connection:
        row = connection.execute(select(jobs).where(jobs.c.id == id)).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, detail="Job not found")
        return public(row)
