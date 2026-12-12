from datetime import UTC, datetime, timedelta
from secrets import randbelow
from uuid import uuid4

from sqlalchemy import insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from unicare_workflow.contracts import ApprovedJob

from .db import attempts, audit, jobs

LEASE = timedelta(seconds=120)
ACTIVE = ("preparing", "running", "verifying", "cancel_requested")
WORKER_TRANSITIONS = {
    "preparing": {"running", "retry_wait", "failed"},
    "running": {"verifying", "retry_wait", "failed"},
    "verifying": {"awaiting_review", "retry_wait", "failed"},
}


class Conflict(RuntimeError):
    pass


def event(db, job_id, revision, state, actor, detail=None):
    db.execute(insert(audit).values(
        id=uuid4(), job_id=job_id, revision=revision, event=state, actor=actor, detail=detail,
    ))


def state_change(db, row, state, actor, **values):
    revision = row["revision"] + 1
    statement = update(jobs).where(jobs.c.id == row["id"], jobs.c.revision == row["revision"])
    changed = db.execute(statement.values(state=state, revision=revision, **values).returning(*jobs.c))
    result = changed.mappings().one_or_none()
    if result is None:
        raise Conflict("Job revision changed")
    event(db, row["id"], revision, state, actor, values.get("error"))
    return result


def enqueue(db, job: ApprovedJob):
    envelope = job.model_dump(mode="json", exclude_none=True)
    statement = pg_insert(jobs).values(
        id=uuid4(), approval_id=job.approval_id, envelope=envelope,
        state="queued", revision=1, attempt=0,
    ).on_conflict_do_nothing().returning(*jobs.c)
    row = db.execute(statement).mappings().one_or_none()
    if row is not None:
        event(db, row["id"], 1, "queued", "product")
        return row
    row = db.execute(select(jobs).where(jobs.c.approval_id == job.approval_id)).mappings().one()
    if row["envelope"] != envelope:
        raise Conflict("An approval already identifies a different job")
    return row


def recover_expired(db, now):
    for row in db.execute(select(jobs).where(
        jobs.c.state.in_(ACTIVE), jobs.c.lease_until < now,
    ).limit(100).with_for_update(skip_locked=True)).mappings().all():
        state_change(db, row, "needs_reconciliation", "recovery", lease=None, lease_until=None, error="lease_expired")
        db.execute(update(attempts).where(attempts.c.id == row["lease"]).values(
            state="needs_reconciliation", finished_at=now,
        ))


def claim(db, job_id=None):
    now = datetime.now(UTC)
    recover_expired(db, now)
    statement = select(jobs).where(
        or_(jobs.c.state == "queued", jobs.c.state == "retry_wait"), jobs.c.ready_at <= now,
    )
    if job_id is not None:
        statement = statement.where(jobs.c.id == job_id)
    row = db.execute(statement.order_by(jobs.c.ready_at, jobs.c.id)
                     .limit(1).with_for_update(skip_locked=True)).mappings().one_or_none()
    if row is None:
        return None
    if ApprovedJob.model_validate(row["envelope"]).expires_at <= now:
        state_change(db, row, "failed", "worker", error="approval_expired")
        return None
    token = uuid4()
    number = row["attempt"] + 1
    db.execute(insert(attempts).values(id=token, job_id=row["id"], number=number, state="preparing"))
    return state_change(db, row, "preparing", "worker", lease=token, lease_until=now + LEASE, attempt=number)


def current(db, id):
    return db.execute(select(jobs).where(jobs.c.id == id).with_for_update()).mappings().one_or_none()


def worker_step(db, id, lease, state, **values):
    row = current(db, id)
    now = datetime.now(UTC)
    if row is None or row["lease"] != lease or row["lease_until"] <= now:
        raise Conflict("Worker lease is no longer active")
    if row["state"] == "cancel_requested":
        state, values = "cancelled", {}
    elif state not in WORKER_TRANSITIONS.get(row["state"], set()):
        raise Conflict("Unexpected worker state transition")
    if state == "retry_wait":
        if row["attempt"] >= 3:
            state = "failed"
        else:
            values["ready_at"] = now + timedelta(seconds=(30, 120)[row["attempt"] - 1] + randbelow(10))
    terminal = state not in ACTIVE
    values.update(lease=None if terminal else lease, lease_until=None if terminal else now + LEASE)
    db.execute(update(attempts).where(attempts.c.id == lease).values(
        state=state, finished_at=now if terminal else None,
    ))
    return state_change(db, row, state, "worker", **values)


def cancel(db, row):
    state = row["state"]
    if state in {"cancelled", "cancel_requested"}:
        return row
    if state in ("queued", "retry_wait", "awaiting_review"):
        return state_change(db, row, "cancelled", "reviewer")
    if state in ACTIVE:
        return state_change(db, row, "cancel_requested", "reviewer")
    raise Conflict("Job is no longer cancellable")
