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
