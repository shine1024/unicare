"""Cross-project environment ledger.

The current version is always the latest installed evidence. An action closes in two steps:
the worker reports the applied version, then the installed version is confirmed by a person
or by collected evidence. Only the confirmation changes the ledger.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, update

from . import inventory_model as inv, ledger_model as model
from .advisory_rules import fixed_for, same_version
from .inventory import create, decode_cursor, encode_cursor, lookup, transaction
from .local_identity import Identity, identity
from .operations import emit

router = APIRouter(prefix="/api/v1", tags=["ledger"])
CLOSED = {"done", "not_affected"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Target(Input):
    asset_id: UUID
    component_id: UUID
    instance_key: str = Field(min_length=1, max_length=80)


class NewActions(Input):
    advisory: str = Field(min_length=1, max_length=100)
    target_version: str | None = Field(None, min_length=1, max_length=200)
    assignee: str | None = Field(None, min_length=1, max_length=200)
    due_on: date | None = None
    targets: list[Target] = Field(default=[], max_length=200)
    not_affected: list[Target] = Field(default=[], max_length=200)


class ActionState(Input):
    state: Literal["open", "in_progress", "on_hold", "not_affected"]
    note: str = Field(min_length=1, max_length=500)


class Work(Input):
    version: str = Field(min_length=1, max_length=200)
    worker: str = Field(min_length=1, max_length=200)


class Verification(Input):
    version: str = Field(min_length=1, max_length=200)
    verification: str = Field(min_length=1, max_length=500)


class Change(Target, Work, Verification):
    reason: str = Field(min_length=1, max_length=500)


def resolve(db, target, actor):
    """Lock the asset so concurrent writers see one another's version."""
    asset = lookup(db, inv.assets, target.asset_id, actor)
    component = lookup(db, inv.components, target.component_id, actor)
    if asset.customer_id != component.customer_id:
        raise HTTPException(404, detail="scope_not_found")
    db.execute(select(inv.assets.c.id).where(inv.assets.c.id == asset.id).with_for_update()).one()
    environment = lookup(db, inv.environments, asset.environment_id, actor)
    return {
        "customer_id": asset.customer_id, "project_id": environment.project_id,
        "environment_id": environment.id, "asset_id": asset.id,
        "component_id": component.id, "instance_key": target.instance_key,
    }


def installed(db, where):
    table = inv.version_evidence
    rows = db.execute(select(table.c.raw_version, table.c.observed_at).where(
        table.c.customer_id == where["customer_id"], table.c.asset_id == where["asset_id"],
        table.c.component_id == where["component_id"], table.c.instance_key == where["instance_key"],
        table.c.kind == "installed",
    ).order_by(table.c.observed_at.desc()).limit(2)).mappings().all()
    if not rows:
        raise HTTPException(409, detail="installed_version_missing")
    if len(rows) == 2 and rows[0].observed_at == rows[1].observed_at and rows[0].raw_version != rows[1].raw_version:
        raise HTTPException(409, detail="installed_version_conflicting")
    return rows[0]


def save_change(db, where, change):
    row = db.execute(insert(model.version_changes).values(**where, **change).returning(
        *model.version_changes.c,
    )).mappings().one()
    emit(db, {key: where[key] for key in ("customer_id", "project_id")}, "version.changed", row.id, {
        "before": row.before_version, "after": row.after_version,
        "action_id": str(row.action_id) if row.action_id else None,
    })
    return dict(row)


def record_change(db, where, current, *, before, after, **details):
    # A collector clock may run ahead; the recorded change must still become the latest evidence.
    changed_at = max(datetime.now(UTC), current.observed_at + timedelta(microseconds=1))
    change_id, evidence_id = uuid4(), uuid4()
    db.execute(insert(inv.version_evidence).values(
        id=evidence_id, kind="installed", raw_version=after, source=f"change:{change_id}",
        observed_at=changed_at,
        **{key: where[key] for key in ("customer_id", "asset_id", "component_id", "instance_key")},
    ))
    return save_change(db, where, {
        "id": change_id, "evidence_id": evidence_id, "before_version": before, "after_version": after,
        "changed_at": changed_at, **details,
    })


def set_action(db, action, state, **values):
    row = db.execute(update(model.actions).where(model.actions.c.id == action.id).values(
        state=state, **values,
    ).returning(*model.actions.c)).mappings().one()
    emit(db, {"customer_id": action.customer_id, "project_id": action.project_id}, "action.state_changed",
         action.id, {"from": action.state, "to": state, "reason": values.get("note")})
    return dict(row)


def confirm_collected(db, evidence):
    """Close actions waiting for confirmation when newly collected evidence shows the applied version."""
    table, key = inv.version_evidence, ("customer_id", "asset_id", "component_id", "instance_key")
    waiting = db.execute(select(model.actions).filter_by(
        **{name: evidence[name] for name in key}, state="verifying",
    ).where(model.actions.c.worked_at < evidence["observed_at"]).order_by(model.actions.c.id).with_for_update()
    ).mappings().all()
    if not waiting or db.execute(select(table.c.id).filter_by(
        **{name: evidence[name] for name in key}, kind="installed",
    ).where(table.c.observed_at >= evidence["observed_at"], table.c.id != evidence["id"]).limit(1)).first():
        return
    version, linked = evidence["raw_version"], False
    for action in waiting:
        if not same_version(version, action.applied_version):
            # The collector may have read another installation, so a person decides what a mismatch means.
            set_action(db, action, "verifying",
                       note=f"버전 불일치 · 수집 {version} · 적용 {action.applied_version}")
            continue
        if not linked:
            save_change(db, {name: action[name] for name in (*key, "project_id", "environment_id")}, {
                "id": uuid4(), "evidence_id": evidence["id"], "action_id": action.id,
                "before_version": action.before_version, "after_version": version, "reason": action.advisory,
                "worker": action.worker, "verification": f"수집 정보로 확인 ({evidence['source']})"[:500],
                "changed_at": evidence["observed_at"],
            })
            linked = True
        set_action(db, action, "done", note=None, closed_at=evidence["observed_at"])


def with_names(table, actor):
    """Select ledger rows with the names people search by, limited to the actor's customer."""
    stmt = select(
        *table.c, inv.customers.c.name.label("customer"), inv.customers.c.internal, inv.projects.c.name.label("project"), inv.projects.c.delivery,
        inv.environments.c.name.label("environment"), inv.assets.c.name.label("asset"),
        inv.assets.c.asset_key, inv.components.c.name.label("component"),
    ).join(inv.customers, inv.customers.c.id == table.c.customer_id).join(
        inv.projects, inv.projects.c.id == table.c.project_id,
    ).join(inv.environments, inv.environments.c.id == table.c.environment_id).join(
        inv.assets, inv.assets.c.id == table.c.asset_id,
    ).join(inv.components, inv.components.c.id == table.c.component_id)
    return stmt if actor.customer_id is None else stmt.where(table.c.customer_id == actor.customer_id)


def window(rows, limit):
    return {
        "items": [dict(row) for row in rows[:limit]],
        "next_cursor": encode_cursor(rows[limit - 1].id) if len(rows) > limit else None,
    }


@router.get("/ledger")
def ledger(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    stmt = select(
        inv.assets.c.id, inv.assets.c.name.label("asset"), inv.assets.c.asset_key, inv.assets.c.note,
        inv.environments.c.name.label("environment"), inv.projects.c.name.label("project"),
        inv.projects.c.delivery, inv.customers.c.name.label("customer"), inv.customers.c.internal,
    ).join(inv.environments, inv.environments.c.id == inv.assets.c.environment_id).join(
        inv.projects, inv.projects.c.id == inv.environments.c.project_id,
    ).join(inv.customers, inv.customers.c.id == inv.assets.c.customer_id).order_by(inv.assets.c.id).limit(limit + 1)
    if actor.customer_id is not None:
        stmt = stmt.where(inv.assets.c.customer_id == actor.customer_id)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(inv.assets.c.id > after)
    result = window(db.execute(stmt).mappings().all(), limit)
    assets = {item["id"]: item for item in result["items"]}
    for item in assets.values():
        item["components"] = []
    table = inv.version_evidence
    latest = select(
        table.c.asset_id, table.c.component_id, table.c.instance_key, table.c.raw_version, table.c.observed_at,
        table.c.source, func.dense_rank().over(
            partition_by=(table.c.asset_id, table.c.component_id, table.c.instance_key),
            order_by=table.c.observed_at.desc(),
        ).label("rank"),
    ).where(table.c.asset_id.in_(assets), table.c.kind == "installed").subquery()
    rows = db.execute(select(
        latest.c.asset_id, latest.c.component_id, latest.c.instance_key, latest.c.observed_at,
        inv.components.c.name, func.array_agg(latest.c.raw_version.distinct()).label("versions"),
        func.array_agg(latest.c.source.distinct()).label("sources"),
    ).join(inv.components, inv.components.c.id == latest.c.component_id).where(latest.c.rank == 1).group_by(
        latest.c.asset_id, latest.c.component_id, latest.c.instance_key, latest.c.observed_at, inv.components.c.name,
    ).order_by(inv.components.c.name, latest.c.instance_key)).mappings()
    for row in rows:
        values = dict(row)
        assets[values.pop("asset_id")]["components"].append(values)
    return result


@router.get("/actions")
def list_actions(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    table = model.actions
    stmt = with_names(table, actor).order_by(table.c.id).limit(limit + 1)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(table.c.id > after)
    return window(db.execute(stmt).mappings().all(), limit)


@router.post("/actions", status_code=201)
def create_actions(body: NewActions, actor: Identity = Depends(identity), db=Depends(transaction)):
    if not body.targets and not body.not_affected:
        raise HTTPException(422, detail="targets_required")
    if body.advisory in set(db.execute(model.awaiting_review()).scalars()):
        raise HTTPException(409, detail="review_pending")
    decided = [(target, "open") for target in body.targets]
    decided += [(target, "not_affected") for target in body.not_affected]
    created = []
    ranges = db.execute(
        select(model.advisories.c.ranges).where(model.advisories.c.code == body.advisory)).scalar_one_or_none() or []
    # A stable lock order keeps overlapping bulk registrations from deadlocking.
    for target, state in sorted(decided, key=lambda item: item[0].asset_id):
        where = resolve(db, target, actor)
        plan = body.model_dump(include={"target_version", "assignee", "due_on"}) if state == "open" else {
            "closed_at": func.now()}
        before = installed(db, where).raw_version
        if state == "open" and body.target_version is None:
            plan["target_version"] = fixed_for(before, ranges)  # Lines such as Tomcat 9 and 11 have different fixes.
        created.append(create(db, model.actions, {
            **where, **plan, "advisory": body.advisory, "state": state, "before_version": before,
        })["id"])
    return {"ids": created}


def open_action(db, id, actor):
    action = lookup(db, model.actions, id, actor)
    action = db.execute(
        select(model.actions).where(model.actions.c.id == action.id).with_for_update()
    ).mappings().one()
    if action.state in CLOSED:
        raise HTTPException(409, detail="action_closed")
    return action


@router.patch("/actions/{id}/state")
def set_state(id: UUID, body: ActionState, actor: Identity = Depends(identity), db=Depends(transaction)):
    action = open_action(db, id, actor)
    return set_action(db, action, body.state, note=body.note,
                      closed_at=func.now() if body.state in CLOSED else None)


@router.post("/actions/{id}/work")
def finish_work(id: UUID, body: Work, actor: Identity = Depends(identity), db=Depends(transaction)):
    action = open_action(db, id, actor)
    if body.version == action.before_version:
        raise HTTPException(409, detail="version_unchanged")
    return set_action(db, action, "verifying", note=None, applied_version=body.version,
                      worker=body.worker, worked_at=datetime.now(UTC))


@router.post("/actions/{id}/verify")
def verify(id: UUID, body: Verification, actor: Identity = Depends(identity), db=Depends(transaction)):
    """Record the version found on the server; the action closes only if it is the applied one."""
    action = lookup(db, model.actions, id, actor)
    where = resolve(db, Target(
        asset_id=action.asset_id, component_id=action.component_id, instance_key=action.instance_key,
    ), actor)
    action = open_action(db, id, actor)
    if action.state != "verifying":
        raise HTTPException(409, detail="work_not_finished")
    current = installed(db, where)
    details = {"reason": action.advisory, "worker": action.worker, "verification": body.verification}
    if same_version(body.version, action.applied_version):
        change = record_change(db, where, current, before=action.before_version, after=body.version,
                               action_id=action.id, **details)
        return set_action(db, action, "done", note=None, closed_at=change["changed_at"])
    if body.version != current.raw_version:
        record_change(db, where, current, before=current.raw_version, after=body.version, **details)
    return set_action(db, action, "in_progress", note=(
        f"버전 불일치 · 확인 {body.version} · 적용 {action.applied_version}"
    ))


@router.get("/version-changes")
def list_changes(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    table = model.version_changes
    stmt = with_names(table, actor).order_by(table.c.changed_at.desc(), table.c.id.desc()).limit(limit + 1)
    after = decode_cursor(cursor)
    if after is not None:
        seen = lookup(db, table, after, actor).changed_at
        stmt = stmt.where((table.c.changed_at < seen) | ((table.c.changed_at == seen) & (table.c.id < after)))
    return window(db.execute(stmt).mappings().all(), limit)


@router.post("/version-changes", status_code=201)
def add_change(body: Change, actor: Identity = Depends(identity), db=Depends(transaction)):
    where = resolve(db, body, actor)
    current = installed(db, where)
    if body.version == current.raw_version:
        raise HTTPException(409, detail="version_unchanged")
    return record_change(
        db, where, current, before=current.raw_version, after=body.version,
        reason=body.reason, worker=body.worker, verification=body.verification,
    )
