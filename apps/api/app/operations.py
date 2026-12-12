from hashlib import sha256
from json import dumps
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update

from . import inventory_model as inventory, operations_model as model
from .inventory import create, lookup, page, transaction
from .local_identity import Identity, identity

router = APIRouter(prefix="/api/v1", tags=["operations"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Contact(Input):
    id: UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    slack_id: str | None = Field(None, max_length=40, pattern=r"^[UW][A-Z0-9]+$")
    notify_email: bool = False
    notify_slack: bool = False


class ContactList(Input):
    rows: list[Contact] = Field(max_length=200)


class Voc(Input):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=5000)
    source: Literal["manual", "support", "monitoring"]
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class Transition(Input):
    state: Literal["triaged", "in_progress", "resolved"]
    reason: str = Field(min_length=1, max_length=500)


STATES = {"open": "triaged", "triaged": "in_progress", "in_progress": "resolved"}


def project_scope(connection, project_id, actor):
    project = lookup(connection, inventory.projects, project_id, actor)
    return {"customer_id": project.customer_id, "project_id": project.id}


def scoped(connection, table, scope):
    return connection.execute(select(table).filter_by(**scope).order_by(table.c.id)).mappings().all()


def emit(connection, scope, kind, subject_id, payload):
    event = create(connection, model.events, {
        **scope, "kind": kind, "subject_id": subject_id, "payload": payload,
    })
    if kind not in {"voc.state_changed", "risk.important"}:
        return event
    for contact in scoped(connection, model.contacts, scope):
        for channel, destination in (("email", contact.email), ("slack", contact.slack_id)):
            if contact[f"notify_{channel}"] and destination:
                create(connection, model.deliveries, {
                    **scope, "event_id": event["id"], "contact_id": contact.id,
                    "channel": channel, "destination": destination, "status": "pending",
                })
    return event


def get_contacts(connection, scope):
    rows = [dict(row) for row in scoped(connection, model.contacts, scope)]
    digest = sha256(dumps(rows, sort_keys=True, default=str).encode()).hexdigest()
    return rows, f'"{digest}"'


@router.get("/projects/{id}/contacts")
def contacts(id: UUID, response: Response, actor: Identity = Depends(identity), db=Depends(transaction)):
    rows, tag = get_contacts(db, project_scope(db, id, actor))
    response.headers["ETag"] = tag
    return {"rows": rows}


@router.put("/projects/{id}/contacts")
def replace_contacts(
    id: UUID, body: ContactList, response: Response, if_match: str | None = Header(None),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    scope = project_scope(db, id, actor)
    db.execute(select(inventory.projects.c.id).where(inventory.projects.c.id == id).with_for_update()).one()
    rows, tag = get_contacts(db, scope)
    if if_match is None:
        raise HTTPException(428, detail="etag_required")
    if if_match != tag:
        raise HTTPException(412, detail="contacts_changed")
    existing = {row["id"]: row for row in rows}
    seen = set()
    for contact in body.rows:
        if contact.id is not None and contact.id not in existing:
            raise HTTPException(404, detail="scope_not_found")
        if contact.id in seen:
            raise HTTPException(422, detail="duplicate_contact")
        data = contact.model_dump(exclude={"id"})
        previous = existing.get(contact.id, {})
        for channel, field in (("email", "email"), ("slack", "slack_id")):
            data[f"{channel}_verified"] = bool(
                data[field] and data[field] == previous.get(field) and previous.get(f"{channel}_verified")
            )
            if data[f"notify_{channel}"] and not data[f"{channel}_verified"]:
                raise HTTPException(422, detail=f"{channel}_destination_unverified")
        if contact.id is None:
            create(db, model.contacts, {**scope, **data})
        else:
            seen.add(contact.id)
            db.execute(update(model.contacts).where(model.contacts.c.id == contact.id).values(**data))
    removed = set(existing) - seen
    if removed:
        db.execute(delete(model.contacts).where(model.contacts.c.id.in_(removed)))
    rows, tag = get_contacts(db, scope)
    response.headers["ETag"] = tag
    return {"rows": rows}


@router.post("/contacts/{id}/verify-local")
def verify_local(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    if actor.customer_id is not None:
        raise HTTPException(403, detail="insufficient_role")
    contact = lookup(db, model.contacts, id, actor)
    db.execute(select(inventory.projects.c.id).where(inventory.projects.c.id == contact.project_id).with_for_update()).one()
    return dict(db.execute(update(model.contacts).where(model.contacts.c.id == id).values(
        email_verified=model.contacts.c.email.is_not(None),
        slack_verified=model.contacts.c.slack_id.is_not(None),
    ).returning(*model.contacts.c)).mappings().one())


@router.get("/projects/{id}/voc")
def list_voc(
    id: UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    return page(db, model.voc, project_scope(db, id, actor), limit, cursor)


@router.post("/projects/{id}/voc", status_code=201)
def add_voc(id: UUID, body: Voc, actor: Identity = Depends(identity), db=Depends(transaction)):
    return create(db, model.voc, {**project_scope(db, id, actor), **body.model_dump(), "state": "open"})


@router.patch("/voc/{id}/state")
def transition_voc(id: UUID, body: Transition, actor: Identity = Depends(identity), db=Depends(transaction)):
    item = lookup(db, model.voc, id, actor)
    stmt = update(model.voc).where(model.voc.c.id == id, model.voc.c.state == item.state)
    if STATES.get(item.state) != body.state:
        raise HTTPException(409, detail="invalid_voc_transition")
    updated = db.execute(stmt.values(state=body.state).returning(*model.voc.c)).mappings().one_or_none()
    if updated is None:
        raise HTTPException(409, detail="voc_changed")
    emit(db, {"customer_id": item.customer_id, "project_id": item.project_id},
         "voc.state_changed", id, {"from": item.state, "to": body.state, "reason": body.reason})
    return dict(updated)


@router.get("/projects/{id}/proposals")
def proposals(
    id: UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    return page(db, model.proposals, project_scope(db, id, actor), limit, cursor)


@router.post("/voc/{id}/proposals", status_code=202)
def propose(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    item = lookup(db, model.voc, id, actor)
    return create(db, model.proposals, {
        "customer_id": item.customer_id, "project_id": item.project_id, "voc_id": id,
        "title": "VOC 재현 절차 및 회귀 검증 제안", "state": "awaiting_review", "author": "fixture",
        "effect": "VOC 재현 조건과 기대 동작을 정리한다.",
        "risk": "고객사 상세 정보는 승인된 검토 범위에만 유지한다.",
        "acceptance": "합성 데이터에서 재현 및 회귀 검증 결과를 남긴다.",
    })


def drain_fake(connection, scope):
    """Deliver only to the synthetic sender, once per delivery row."""
    pending = connection.execute(
        select(model.deliveries).filter_by(**scope, status="pending")
        .order_by(model.deliveries.c.id).limit(200).with_for_update(skip_locked=True)
    ).mappings()
    confirmed = 0
    for row in pending:
        contact = connection.execute(select(model.contacts).filter_by(**scope, id=row.contact_id)).mappings().one_or_none()
        address_key = "email" if row.channel == "email" else "slack_id"
        valid = bool(contact and contact[f"notify_{row.channel}"] and contact[address_key] == row.destination)
        connection.execute(update(model.deliveries).where(model.deliveries.c.id == row.id).values(
            status="fake_delivered" if valid else "cancelled", attempts=row.attempts + 1,
        ))
        confirmed += int(valid)
    return confirmed


@router.post("/projects/{id}/notifications/fake-drain")
def fake_drain(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    return {"fake_delivered": drain_fake(db, project_scope(db, id, actor))}
