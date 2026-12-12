from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as inv, operations_model as ops
from .inventory import page, transaction
from .local_identity import Identity, identity
from .operations import emit, project_scope
from .risk_rules import RULES, evaluate
from .versions import FRESHNESS

router = APIRouter(prefix="/api/v1", tags=["risk"])


@router.get("/projects/{id}/risks")
def list_risks(
    id: UUID, kind: Literal["cve", "eos", "compatibility"] | None = None,
    status: Literal["affected", "clear", "unknown"] | None = None,
    severity: Literal["high", "medium", "low"] | None = None,
    environment_id: UUID | None = None, limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, max_length=22), actor: Identity = Depends(identity),
    db=Depends(transaction),
):
    scope = project_scope(db, id, actor)
    filters = {"kind": kind, "status": status, "severity": severity, "environment_id": environment_id}
    return page(db, ops.risks, {**scope, **{k: v for k, v in filters.items() if v is not None}}, limit, cursor)


@router.post("/projects/{id}/risks/evaluate")
def evaluate_project(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    from uuid import uuid4

    scope = project_scope(db, id, actor)
    evidence = inv.version_evidence
    known = {rule.package for rule in RULES}
    observations = db.execute(
        select(
            evidence.c.id, evidence.c.asset_id, evidence.c.instance_key, evidence.c.kind,
            evidence.c.observed_at, evidence.c.raw_version, inv.assets.c.environment_id,
            inv.components.c.package_key,
        )
        .join(inv.assets, inv.assets.c.id == evidence.c.asset_id)
        .join(inv.environments, inv.environments.c.id == inv.assets.c.environment_id)
        .join(inv.components, inv.components.c.id == evidence.c.component_id)
        .where(inv.environments.c.project_id == id, evidence.c.customer_id == scope["customer_id"],
               inv.components.c.package_key.in_(known), evidence.c.kind.in_(["installed", "running"]))
        .order_by(evidence.c.observed_at.desc(), evidence.c.id.desc())
    ).mappings()
    latest = {}
    for row in observations:
        key = (row.asset_id, row.instance_key, row.package_key, row.kind)
        previous = latest.setdefault(key, [])
        if not previous or previous[0].observed_at == row.observed_at:
            previous.append(row)
    now = datetime.now(UTC)
    count = 0
    for key in sorted(latest, key=str):
        rows = latest[key]
        first = rows[0]
        values = {row.raw_version for row in rows} if first.observed_at >= now - FRESHNESS else set()
        for rule in RULES:
            if rule.package != first.package_key:
                continue
            state, reason = evaluate(rule, values, now.date())
            values_to_save = {
                **scope, "id": uuid4(), "environment_id": first.environment_id, "evidence_id": first.id,
                "rule_id": rule.id, "rule_version": rule.version, "kind": rule.kind,
                "severity": rule.severity, "status": state, "source": rule.source, "reason": reason,
            }
            stmt = insert(ops.risks).values(**values_to_save).on_conflict_do_nothing().returning(ops.risks.c.id)
            finding = db.execute(stmt).scalar_one_or_none()
            if finding is None:
                continue
            count += 1
            if state == "affected" and rule.severity == "high":
                emit(db, scope, "risk.important", finding, {"rule_id": rule.id, "kind": rule.kind})
    return {"created": count}
