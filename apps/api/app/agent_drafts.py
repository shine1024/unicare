"""Review queue between the agent and the ledger.

A vulnerability the agent finds is listed at once, marked as awaiting review. Verdicts, actions and
versions change only when a person approves the exact payload they were shown. Approval reuses the
same operations people call directly.
"""

from datetime import date
from hashlib import sha256
from json import dumps
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, Field, ValidationError
from sqlalchemy import delete, func, or_, select, update

from . import ledger_model as model
from .advisories import Advisory, add_advisory, assess
from .inventory import create, decode_cursor, transaction
from .ledger import (
    CLOSED, Change, Input, NewActions, Target, Verification, Work, add_change, create_actions, finish_work,
    installed, resolve, verify, window, with_names,
)
from .local_identity import Identity, identity

router = APIRouter(prefix="/api/v1", tags=["agent"])


class ActionResult(Input):
    """What the user told the agent about finished work; without verification only the work is recorded."""
    action_id: UUID
    version: str = Field(min_length=1, max_length=200)
    worker: str = Field(min_length=1, max_length=200)
    verification: str | None = Field(None, min_length=1, max_length=500)


class Draft(Input):
    kind: Literal["advisory", "action_result", "version_change"]
    title: str = Field(min_length=1, max_length=200)
    report: str = Field(min_length=1, max_length=10000)
    questions: list[str] = Field(default=[], max_length=20)
    payload: dict


class Approval(Input):
    subject_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    targets: list[Target] = Field(default=[], max_length=200)
    not_affected: list[Target] = Field(default=[], max_length=200)
    target_version: str | None = Field(None, min_length=1, max_length=200)
    assignee: str | None = Field(None, min_length=1, max_length=200)
    due_on: date | None = None


class Revision(Input):
    subject_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    payload: dict


class Rejection(Input):
    note: str = Field(min_length=1, max_length=1000)


PAYLOADS = {"advisory": Advisory, "action_result": ActionResult, "version_change": Change}


def staff(actor: Identity = Depends(identity)):
    if actor.customer_id is not None:
        raise HTTPException(403, detail="insufficient_role")
    return actor


def parse_payload(kind, payload):
    try:
        return PAYLOADS[kind].model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(422, detail="invalid_input") from exc


def subject_hash(draft):
    return sha256(dumps([str(draft["id"]), draft["payload"]], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def action_row(db, actor, id):
    return db.execute(with_names(model.actions, actor).where(model.actions.c.id == id)).mappings().one_or_none()


def check_target(db, actor, kind, body, registered=None):
    """Refuse a draft that could not be approved, while the agent can still correct it."""
    if kind == "advisory":
        table, codes = model.advisories, [body.code, *body.related_codes]
        if db.execute(select(table.c.id).where(
            table.c.code != (registered or ""), table.c.code.in_(codes) | or_(*(table.c.related_codes.contains([code]) for code in codes)),
        )).first():
            raise HTTPException(409, detail="advisory_exists")
    elif kind == "action_result":
        action = action_row(db, actor, body.action_id)
        if action is None:
            raise HTTPException(404, detail="scope_not_found")
        if action.state in CLOSED:
            raise HTTPException(409, detail="action_closed")
        if action.state != "verifying" and body.version == action.before_version:
            raise HTTPException(409, detail="version_unchanged")
    elif installed(db, resolve(db, body, actor)).raw_version == body.version:
        raise HTTPException(409, detail="version_unchanged")


def view(db, actor, draft):
    """Add what the reviewer needs to see now, judged against current versions."""
    item = {**draft, "subject_hash": subject_hash(draft)}
    if draft["state"] != "pending":
        return item
    payload = draft["payload"]
    if draft["kind"] == "advisory":
        item["check"] = assess(db, actor, payload)
    elif draft["kind"] == "action_result":
        item["action"] = action_row(db, actor, UUID(payload["action_id"]))
    else:
        rows = assess(db, actor, {"code": "", "component": component_name(db, payload), "ranges": [], "unaffected_lines": []})
        item["target"] = next((row for row in rows if str(row["asset_id"]) == payload["asset_id"]
                               and str(row["component_id"]) == payload["component_id"]
                               and row["instance_key"] == payload["instance_key"]), None)
    return item


def component_name(db, payload):
    from .inventory_model import components
    return db.execute(select(components.c.name).where(components.c.id == UUID(payload["component_id"]))).scalar_one()


def pending(db, id, expected_hash=None):
    table = model.agent_drafts
    draft = db.execute(select(table).where(table.c.id == id).with_for_update()).mappings().one_or_none()
    if draft is None:
        raise HTTPException(404, detail="scope_not_found")
    if draft.state != "pending":
        raise HTTPException(409, detail="draft_reviewed")
    if expected_hash is not None and subject_hash(draft) != expected_hash:
        raise HTTPException(409, detail="draft_changed")
    return draft


def save(db, id, **values):
    table = model.agent_drafts
    return db.execute(update(table).where(table.c.id == id).values(**values).returning(*table.c)).mappings().one()


@router.get("/agent-drafts")
def list_drafts(
    state: Literal["pending", "reviewed"] = "pending", limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, max_length=22), actor: Identity = Depends(staff), db=Depends(transaction),
):
    table = model.agent_drafts
    stmt = select(table).where((table.c.state == "pending") == (state == "pending"))
    after = decode_cursor(cursor)
    if after is not None:
        seen = db.execute(select(table.c.created_at).where(table.c.id == after)).scalar_one_or_none()
        if seen is None:
            raise HTTPException(422, detail="invalid_cursor")
        stmt = stmt.where((table.c.created_at < seen) | ((table.c.created_at == seen) & (table.c.id < after)))
    result = window(db.execute(
        stmt.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit + 1)
    ).mappings().all(), limit)
    result["items"] = [view(db, actor, item) for item in result["items"]]
    return result


@router.post("/agent-drafts", status_code=201)
def submit(body: Draft, actor: Identity = Depends(staff), db=Depends(transaction)):
    payload = parse_payload(body.kind, body.payload)
    check_target(db, actor, body.kind, payload)
    stored = payload.model_dump(mode="json")
    table = model.agent_drafts
    if body.kind == "advisory":
        add_advisory(payload, actor, db)
    elif body.kind == "action_result" and db.execute(select(table.c.id).where(
        table.c.state == "pending", table.c.payload["action_id"].astext == stored["action_id"],
    )).first():
        raise HTTPException(409, detail="draft_exists")
    return view(db, actor, create(db, table, {
        **body.model_dump(exclude={"payload"}), "payload": stored, "state": "pending",
    }))


@router.put("/agent-drafts/{id}")
def revise(id: UUID, body: Revision, actor: Identity = Depends(staff), db=Depends(transaction)):
    draft = pending(db, id, body.subject_hash)
    payload = parse_payload(draft.kind, body.payload)
    check_target(db, actor, draft.kind, payload, draft.payload.get("code"))
    if draft.kind == "advisory":
        table = model.advisories
        db.execute(update(table).where(table.c.code == draft.payload["code"]).values(**payload.model_dump()))
    return view(db, actor, dict(save(db, id, payload=payload.model_dump(mode="json"))))


@router.post("/agent-drafts/{id}/reject")
def reject(id: UUID, body: Rejection, actor: Identity = Depends(staff), db=Depends(transaction)):
    draft = pending(db, id)
    if draft.kind == "advisory":
        # The draft keeps what was registered; nothing can refer to the entry before review.
        db.execute(delete(model.advisories).where(model.advisories.c.code == draft.payload["code"]))
    return view(db, actor, dict(save(db, id, state="rejected", review_note=body.note, reviewed_at=func.now())))


@router.post("/agent-drafts/{id}/approve")
def approve(id: UUID, body: Approval, actor: Identity = Depends(staff), db=Depends(transaction)):
    draft = pending(db, id, body.subject_hash)
    payload = parse_payload(draft.kind, draft.payload)
    check_target(db, actor, draft.kind, payload, draft.payload.get("code"))
    save(db, id, state="approved", reviewed_at=func.now())
    if draft.kind == "advisory":
        result = {"code": payload.code, "targets": len(body.targets), "not_affected": len(body.not_affected)}
        if body.targets or body.not_affected:
            create_actions(NewActions(advisory=payload.code, **body.model_dump(exclude={"subject_hash"})), actor, db)
    elif draft.kind == "action_result":
        action = action_row(db, actor, payload.action_id)
        if action.state != "verifying":
            action = finish_work(action["id"], Work(version=payload.version, worker=payload.worker), actor, db)
        if payload.verification:
            action = verify(action["id"], Verification(
                version=payload.version, verification=payload.verification), actor, db)
        result = {"action_id": str(action["id"]), "state": action["state"]}
    else:
        result = {"change_id": str(add_change(payload, actor, db)["id"])}
    return view(db, actor, dict(save(db, id, result=result)))


class WatchRun(Input):
    since: AwareDatetime
    until: AwareDatetime
    components: list[str] = Field(max_length=100)
    unchecked: list[str] = Field(default=[], max_length=100)
    candidates: list[str] = Field(default=[], max_length=2000)
    submitted: list[str] = Field(default=[], max_length=2000)
    errors: list[str] = Field(default=[], max_length=100)
    summary: str | None = Field(None, max_length=20000)


@router.get("/watch-runs")
def list_watch_runs(
    limit: int = Query(20, ge=1, le=200), actor: Identity = Depends(staff), db=Depends(transaction),
):
    table = model.watch_runs
    rows = db.execute(select(table).order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit)).mappings()
    return {"items": [dict(row) for row in rows]}


@router.post("/watch-runs", status_code=201)
def record_watch_run(body: WatchRun, actor: Identity = Depends(staff), db=Depends(transaction)):
    return create(db, model.watch_runs, body.model_dump())
