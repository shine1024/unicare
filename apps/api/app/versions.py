from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as model
from .inventory import decode_cursor, encode_cursor, lookup, transaction
from .ledger import confirm_collected
from .local_identity import Identity, identity

router = APIRouter(prefix="/api/v1", tags=["versions"])
table = model.version_evidence
FRESHNESS = timedelta(days=7)


class VersionKind(StrEnum):
    installed = "installed"
    running = "running"
    declared = "declared"
    resolved = "resolved"
    deployed = "deployed"
    standard = "standard"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    component_id: UUID
    instance_key: str = Field(min_length=1, max_length=80)
    kind: VersionKind
    raw_version: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=500)
    observed_at: AwareDatetime


def record_evidence(connection, asset, body):
    evidence = {"id": uuid4(), "customer_id": asset.customer_id, "asset_id": asset.id, **body.model_dump()}
    saved = connection.execute(
        insert(table).values(**evidence).on_conflict_do_nothing().returning(table.c.id)
    ).scalar_one_or_none()
    if saved is not None and body.kind == VersionKind.installed:
        confirm_collected(connection, evidence)
    return saved


@router.post("/assets/{id}/versions", status_code=201, responses={200: {"description": "Duplicate observation"}})
def add_evidence(
    id: UUID, body: Evidence, response: Response, actor: Identity = Depends(identity),
    connection=Depends(transaction),
):
    asset = lookup(connection, model.assets, id, actor)
    component = lookup(connection, model.components, body.component_id, actor)
    if asset.customer_id != component.customer_id:
        raise HTTPException(404, detail="scope_not_found")
    if body.observed_at > datetime.now(UTC) + timedelta(minutes=5):
        raise HTTPException(422, detail="observation_in_future")
    evidence_id = record_evidence(connection, asset, body)
    if evidence_id is None:
        response.status_code = 200
    return {"evidence_id": evidence_id}


def classify(rows, now):
    if not rows:
        return {"state": "missing", "evidence": []}
    if len({row["raw_version"] for row in rows}) > 1:
        state = "conflicting"
    else:
        state = "stale" if rows[0]["observed_at"] < now - FRESHNESS else "current"
    return {"state": state, "evidence": rows}


@router.get("/assets/{id}/versions")
def list_versions(
    id: UUID, component_id: UUID | None = None, type: VersionKind | None = None,
    cursor: str | None = Query(None, max_length=22), limit: int = Query(50, ge=1, le=200),
    actor: Identity = Depends(identity), connection=Depends(transaction),
):
    a = lookup(connection, model.assets, id, actor)
    scope = (table.c.asset_id == a.id, table.c.customer_id == a.customer_id)
    keys = select(table.c.component_id).where(*scope).distinct().order_by(table.c.component_id).limit(limit + 1)
    if component_id is not None:
        keys = keys.where(table.c.component_id == component_id)
    after = decode_cursor(cursor)
    if after is not None:
        keys = keys.where(table.c.component_id > after)
    ids = connection.scalars(keys).all()
    selected = ids[:limit]
    latest = select(
        table.c.id, table.c.component_id, table.c.instance_key, table.c.kind,
        table.c.raw_version, table.c.source, table.c.observed_at,
        func.dense_rank().over(
            partition_by=(table.c.component_id, table.c.instance_key, table.c.kind),
            order_by=table.c.observed_at.desc(),
        ).label("rank"),
    ).where(*scope, table.c.component_id.in_(selected)).subquery()
    rows = connection.execute(
        select(latest).where(latest.c.rank == 1).order_by(latest.c.instance_key, latest.c.id)
    ).mappings()
    instances = {component: {} for component in selected}
    for row in rows:
        instance = instances[row["component_id"]].setdefault(row["instance_key"], {})
        instance.setdefault(row["kind"], []).append(
            {key: row[key] for key in ("id", "raw_version", "source", "observed_at")}
        )
    now = datetime.now(UTC)
    kinds = list(VersionKind) if type is None else [type]
    items = []
    for component in selected:
        installations = []
        for instance, by_kind in instances[component].items():
            axes = {kind: classify(by_kind.get(kind, []), now) for kind in kinds}
            differences = []
            # Only compare current exact installation/runtime observations in P1.
            installed, running = axes.get("installed"), axes.get("running")
            if installed and running and installed["state"] == running["state"] == "current":
                if installed["evidence"][0]["raw_version"] != running["evidence"][0]["raw_version"]:
                    differences.append("installed_vs_running")
            installations.append({
                "instance_key": instance, "versions": axes, "differences": differences,
            })
        items.append({"component_id": component, "installations": installations})
    return {"items": items, "next_cursor": encode_cursor(selected[-1]) if len(ids) > limit else None}


@router.get("/assets/{id}/versions/history")
def version_history(
    id: UUID, component_id: UUID, instance_key: str, type: VersionKind,
    cursor: str | None = Query(None, max_length=22), limit: int = Query(50, ge=1, le=200),
    actor: Identity = Depends(identity), connection=Depends(transaction),
):
    asset = lookup(connection, model.assets, id, actor)
    component = lookup(connection, model.components, component_id, actor)
    if asset.customer_id != component.customer_id:
        raise HTTPException(404, detail="scope_not_found")
    scope = (
        table.c.customer_id == asset.customer_id, table.c.asset_id == id,
        table.c.component_id == component_id, table.c.instance_key == instance_key, table.c.kind == type,
    )
    stmt = select(table.c.id, table.c.raw_version, table.c.source, table.c.observed_at)
    stmt = stmt.where(*scope).order_by(table.c.observed_at.desc(), table.c.id.desc()).limit(limit + 1)
    after = decode_cursor(cursor)
    if after is not None:
        seen = connection.execute(select(table.c.observed_at).where(*scope, table.c.id == after)).scalar_one_or_none()
        if seen is None:
            raise HTTPException(422, detail="invalid_cursor")
        stmt = stmt.where(
            (table.c.observed_at < seen) | ((table.c.observed_at == seen) & (table.c.id < after))
        )
    rows = connection.execute(stmt).mappings().all()
    return {
        "items": [dict(row) for row in rows[:limit]],
        "next_cursor": encode_cursor(rows[limit - 1].id) if len(rows) > limit else None,
    }
