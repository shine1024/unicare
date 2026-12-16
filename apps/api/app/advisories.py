from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select

from . import inventory_model as inv, ledger_model as model
from .advisory_rules import in_line, judge, parse
from .inventory import create, decode_cursor, transaction
from .ledger import Input, window
from .local_identity import Identity, identity

router = APIRouter(prefix="/api/v1", tags=["advisories"])
LINE = r"^\d{1,4}(\.\d{1,4}){0,3}$"
LIMIT = 1000


class Range(Input):
    line: str = Field(pattern=LINE)
    start: str | None = Field(None, max_length=100)
    # With neither bound the whole line is affected and will not be fixed. An unknown fix belongs in `last`.
    last: str | None = Field(None, max_length=100)
    fixed: str | None = Field(None, max_length=100)

    @model_validator(mode="after")
    def check(self):
        if self.last is not None and self.fixed is not None:
            raise ValueError("Use either the last affected version or the first fixed version")
        bounds = [parse(value) if value.strip() else None
                  for value in (self.start, self.last, self.fixed) if value is not None]
        if None in bounds or not all(in_line(bound, self.line) for bound in bounds) or bounds != sorted(bounds):
            raise ValueError("Range bounds must be ordered versions within the line")
        return self


class Advisory(Input):
    code: str = Field(min_length=1, max_length=100)
    alias: str | None = Field(None, max_length=200)
    related_codes: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default=[], max_length=100)
    component: str = Field(min_length=1, max_length=200)
    severity: str | None = Field(None, max_length=200)
    summary: str = Field(min_length=1, max_length=5000)
    criteria: str | None = Field(None, max_length=5000)
    ranges: list[Range] = Field(max_length=50)
    unaffected_lines: list[str] = Field(default=[], max_length=50)
    remediation: str = Field(min_length=1, max_length=5000)
    mitigation: str | None = Field(None, max_length=5000)
    source: str = Field(min_length=1, max_length=5000)
    note: str | None = Field(None, max_length=5000)
    received_on: date

    @field_validator("unaffected_lines")
    @classmethod
    def check_lines(cls, lines):
        if not all(parse(line) and line.replace(".", "").isdigit() for line in lines):
            raise ValueError("Expected version lines")
        return lines


@router.get("/advisories")
def list_advisories(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), db=Depends(transaction),
):
    table = model.advisories
    waiting = set(db.execute(model.awaiting_review()).scalars())
    visible = select(table)
    if actor.customer_id is not None:
        visible = visible.where(table.c.code.not_in(waiting))  # Customers only see what staff have reviewed.
    after = decode_cursor(cursor)
    if after is not None:
        visible = visible.where(table.c.id > after)
    result = window(db.execute(visible.order_by(table.c.id).limit(limit + 1)).mappings().all(), limit)
    result["items"] = [{**item, "awaiting_review": item["code"] in waiting} for item in result["items"]]
    return result


@router.post("/advisories", status_code=201)
def add_advisory(body: Advisory, actor: Identity = Depends(identity), db=Depends(transaction)):
    # Every customer sees the record, so only staff who manage all customers may add one.
    if actor.customer_id is not None:
        raise HTTPException(403, detail="insufficient_role")
    return create(db, model.advisories, body.model_dump())


@router.get("/advisories/{id}/check")
def check(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    advisory = db.execute(select(model.advisories).where(model.advisories.c.id == id)).mappings().one_or_none()
    if advisory is None or actor.customer_id is not None and advisory.code in set(
            db.execute(model.awaiting_review()).scalars()):
        raise HTTPException(404, detail="scope_not_found")
    return {"items": assess(db, actor, advisory)}


def assess(db, actor, advisory):
    """Judge every visible installation of the component against its current version."""
    table = inv.version_evidence
    ranked = select(
        table.c.customer_id, table.c.asset_id, table.c.component_id, table.c.instance_key, table.c.raw_version,
        func.dense_rank().over(
            partition_by=(table.c.asset_id, table.c.component_id, table.c.instance_key),
            order_by=table.c.observed_at.desc(),
        ).label("rank"),
    ).join(inv.components, inv.components.c.id == table.c.component_id).where(
        table.c.kind == "installed", func.lower(inv.components.c.name) == advisory["component"].lower(),
    )
    if actor.customer_id is not None:
        ranked = ranked.where(table.c.customer_id == actor.customer_id)
    ranked = ranked.subquery()
    current = select(
        ranked.c.customer_id, ranked.c.asset_id, ranked.c.component_id, ranked.c.instance_key,
        func.array_agg(ranked.c.raw_version.distinct()).label("versions"),
    ).where(ranked.c.rank == 1).group_by(
        ranked.c.customer_id, ranked.c.asset_id, ranked.c.component_id, ranked.c.instance_key,
    ).subquery()
    actions = model.actions
    rows = db.execute(select(
        current.c.asset_id, current.c.component_id, current.c.instance_key, current.c.versions,
        inv.assets.c.asset_key, inv.environments.c.name.label("environment"),
        inv.projects.c.name.label("project"), inv.projects.c.delivery, inv.customers.c.name.label("customer"), inv.customers.c.internal,
        actions.c.state, actions.c.before_version,
    ).join(inv.assets, inv.assets.c.id == current.c.asset_id).join(
        inv.environments, inv.environments.c.id == inv.assets.c.environment_id,
    ).join(inv.projects, inv.projects.c.id == inv.environments.c.project_id).join(
        inv.customers, inv.customers.c.id == current.c.customer_id,
    ).outerjoin(actions, (actions.c.asset_id == current.c.asset_id) & (actions.c.advisory == advisory["code"])
                & (actions.c.component_id == current.c.component_id)
                & (actions.c.instance_key == current.c.instance_key)
    ).order_by(inv.customers.c.name, inv.assets.c.asset_key, current.c.asset_id).limit(LIMIT + 1)).mappings().all()
    if len(rows) > LIMIT:
        # A silently shortened list would read as "everything checked".
        raise HTTPException(409, detail="too_many_installations")
    items = []
    for row in rows:
        verdict, reason = judge(row.versions, advisory["ranges"], advisory["unaffected_lines"])
        items.append({**row, "verdict": verdict, "reason": reason})
    return items
