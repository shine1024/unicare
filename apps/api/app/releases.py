"""Synthetic release rehearsal. Applies only to the local fake target ledger."""

from base64 import b64decode
from binascii import Error
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from json import dumps
import os
from secrets import compare_digest
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as inv, operations_model as model
from .inventory import create, lookup, transaction
from .local_identity import CUSTOMER_A, Identity, bearer, identity
from .operations import emit, project_scope

router = APIRouter(prefix="/api/v1", tags=["synthetic releases"])


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Artifact(Input):
    commit_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    artifact_b64: str = Field(min_length=4, max_length=1_500_000)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Approval(Input):
    environment_id: UUID
    mode: Literal["deploy", "rollback"]
    subject_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=1, max_length=500)


class Rehearsal(Input):
    approval_id: UUID
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    simulate_failure: bool = False


def release_reviewer(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = os.environ.get("UNICARE_LOCAL_TOKEN_RELEASE_REVIEWER_A", "")
    other = {os.environ.get(f"UNICARE_LOCAL_TOKEN_{role}", "") for role in
             ("ADMIN", "CUSTOMER_A", "CUSTOMER_B", "REVIEWER_A")}
    if (os.environ.get("UNICARE_LOCAL_AUTH") != "1" or len(token) < 24
            or token in other or credentials is None
            or not compare_digest(token.encode(), credentials.credentials.encode())):
        raise HTTPException(403, detail="release_reviewer_required")
    return Identity(CUSTOMER_A)


def release_hash(release, environment, mode):
    values = [str(release.id), release.commit_sha, release.digest, str(environment), mode]
    return sha256(dumps(values, separators=(",", ":")).encode()).hexdigest()


def release_scope(release):
    return {"customer_id": release.customer_id, "project_id": release.project_id}


@router.post("/projects/{id}/synthetic-releases", status_code=201)
def register_release(id: UUID, body: Artifact, actor: Identity = Depends(identity), db=Depends(transaction)):
    scope = project_scope(db, id, actor)
    try:
        artifact = b64decode(body.artifact_b64, validate=True)
    except Error as exc:
        raise HTTPException(422, detail="invalid_artifact_encoding") from exc
    if sha256(artifact).hexdigest() != body.digest:
        raise HTTPException(409, detail="artifact_digest_mismatch")
    release = create(db, model.releases, {
        **scope, "commit_sha": body.commit_sha, "artifact": artifact, "digest": body.digest,
    })
    emit(db, scope, "release.registered", release["id"], {"digest": body.digest})
    return {k: release[k] for k in ("id", "commit_sha", "digest")}


@router.get("/releases/{id}/approval-subject")
def subject(id: UUID, environment_id: UUID, mode: Literal["deploy", "rollback"],
            actor: Identity = Depends(identity), db=Depends(transaction)):
    release = lookup(db, model.releases, id, actor)
    target = lookup(db, inv.environments, environment_id, actor)
    if target.project_id != release.project_id:
        raise HTTPException(404, detail="scope_not_found")
    return {"subject_hash": release_hash(release, environment_id, mode)}


@router.post("/releases/{id}/approvals", status_code=201)
def approve_release(id: UUID, body: Approval, actor: Identity = Depends(release_reviewer), db=Depends(transaction)):
    release = lookup(db, model.releases, id, actor)
    target = lookup(db, inv.environments, body.environment_id, actor)
    if target.project_id != release.project_id:
        raise HTTPException(404, detail="scope_not_found")
    if release_hash(release, target.id, body.mode) != body.subject_hash:
        raise HTTPException(409, detail="approval_subject_changed")
    scope = release_scope(release)
    expiry = datetime.now(UTC) + timedelta(minutes=30)
    approval = create(db, model.release_approvals, {
        **scope, "release_id": id, "environment_id": target.id, "subject_hash": body.subject_hash,
        "mode": body.mode, "reviewer": "release-reviewer-a", "expires_at": expiry,
    })
    emit(db, scope, "release.approved", approval["id"],
         {"environment_id": str(target.id), "subject_hash": body.subject_hash, "reason": body.reason})
    return {"approval_id": approval["id"], "expires_at": expiry}


@router.post("/environments/{id}/synthetic-deployments", status_code=201)
def deploy(id: UUID, body: Rehearsal, actor: Identity = Depends(identity), db=Depends(transaction)):
    target = lookup(db, inv.environments, id, actor)
    approval = lookup(db, model.release_approvals, body.approval_id, actor)
    if approval.environment_id != id or approval.project_id != target.project_id:
        raise HTTPException(404, detail="scope_not_found")
    release = lookup(db, model.releases, approval.release_id, actor)
    if body.digest != release.digest or sha256(release.artifact).hexdigest() != release.digest:
        raise HTTPException(409, detail="artifact_digest_mismatch")
    if release_hash(release, id, approval.mode) != approval.subject_hash:
        raise HTTPException(409, detail="approval_subject_changed")
    db.execute(select(inv.environments.c.id).where(inv.environments.c.id == id).with_for_update()).one()
    existing = db.execute(select(model.deployments).filter_by(approval_id=approval.id)).mappings().one_or_none()
    if existing:
        return dict(existing)
    if approval.expires_at <= datetime.now(UTC):
        raise HTTPException(409, detail="release_approval_expired")
    scope = release_scope(release)
    current = db.execute(select(model.deployment_targets.c.release_id).filter_by(
        environment_id=id, **scope,
    )).scalar_one_or_none()
    if approval.mode == "rollback":
        history = db.execute(select(model.deployments.c.id).filter_by(
            **scope, environment_id=id, release_id=release.id, state="applied",
        ).limit(1)).scalar_one_or_none()
        if history is None or current == release.id:
            raise HTTPException(409, detail="rollback_target_unavailable")
    state = "restored" if body.simulate_failure and current else "failed" if body.simulate_failure else "applied"
    if state == "applied":
        db.execute(insert(model.deployment_targets).values(**scope, environment_id=id, release_id=release.id)
                   .on_conflict_do_update(index_elements=["customer_id", "environment_id"],
                                          set_={"release_id": release.id}))
    record = create(db, model.deployments, {
        **scope, "approval_id": approval.id, "release_id": release.id, "environment_id": id,
        "previous_release_id": current, "state": state,
    })
    emit(db, scope, f"deployment.{state}", record["id"],
         {"mode": approval.mode, "environment_id": str(id), "digest": release.digest})
    return record


@router.get("/projects/{id}/synthetic-releases")
def list_releases(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    table = model.releases
    statement = select(table.c.id, table.c.commit_sha, table.c.digest, table.c.created_at)
    rows = db.execute(statement.filter_by(**project_scope(db, id, actor)).order_by(table.c.created_at.desc()).limit(100))
    return {"items": [dict(row) for row in rows.mappings()]}


@router.get("/projects/{id}/synthetic-deployments")
def list_deployments(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    table = model.deployments
    rows = db.execute(select(table).filter_by(**project_scope(db, id, actor))
                      .order_by(table.c.created_at.desc()).limit(100))
    return {"items": [dict(row) for row in rows.mappings()]}
