import os
from datetime import UTC, datetime, timedelta
from secrets import compare_digest
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select, update

from unicare_workflow.contracts import ApprovedJob, WorkSpec, subject_hash

from . import operations_model as model
from .inventory import lookup, transaction
from .local_identity import CUSTOMER_A, Identity, bearer, identity
from .operations import emit, project_scope

router = APIRouter(prefix="/api/v1", tags=["development"])


def reviewer(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = os.environ.get("UNICARE_LOCAL_TOKEN_REVIEWER_A", "")
    operator_tokens = {os.environ.get(f"UNICARE_LOCAL_TOKEN_{role}", "") for role in ("ADMIN", "CUSTOMER_A", "CUSTOMER_B")}
    if (os.environ.get("UNICARE_LOCAL_AUTH") != "1" or len(token) < 24
            or token in operator_tokens or credentials is None
            or not compare_digest(credentials.credentials.encode(), token.encode())):
        raise HTTPException(403, detail="development_reviewer_required")
    return Identity(CUSTOMER_A)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern=r"^(approve|reject)$")
    reason: str = Field(min_length=1, max_length=500)
    subject_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    spec: WorkSpec


@router.post("/proposals/{id}/approvals", status_code=201)
def approve_proposal(id: UUID, body: Review, actor: Identity = Depends(reviewer), db=Depends(transaction)):
    proposal = lookup(db, model.proposals, id, actor)
    if (body.spec.customer_id, body.spec.project_id) != (proposal.customer_id, proposal.project_id):
        raise HTTPException(404, detail="scope_not_found")
    if body.subject_hash != subject_hash(body.spec):
        raise HTTPException(409, detail="approval_subject_changed")
    state = "approved" if body.decision == "approve" else "rejected"
    modified = db.execute(update(model.proposals).where(
        model.proposals.c.id == id, model.proposals.c.state == "awaiting_review",
    ).values(state=state).returning(model.proposals.c.id)).scalar_one_or_none()
    if modified is None:
        raise HTTPException(409, detail="proposal_already_reviewed")
    scope = {"customer_id": proposal.customer_id, "project_id": proposal.project_id}
    emit(db, scope, f"proposal.{state}", id, {"subject_hash": body.subject_hash, "reason": body.reason})
    if state == "rejected":
        return {"state": state}
    envelope = ApprovedJob(
        approval_id=uuid4(), proposal_id=id, spec=body.spec, subject_hash=body.subject_hash,
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.execute(insert(model.development_approvals).values(
        **scope, id=envelope.approval_id, proposal_id=id, reviewer="reviewer-a",
        subject_hash=body.subject_hash, envelope=envelope.model_dump(mode="json"), dispatch_state="pending",
    ))
    return {"state": state, "approval_id": envelope.approval_id}


@router.get("/projects/{id}/development-approvals")
def approval_status(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    table = model.development_approvals
    statement = select(table.c.id, table.c.proposal_id, table.c.subject_hash, table.c.dispatch_state, table.c.job_id)
    rows = db.execute(statement.filter_by(**project_scope(db, id, actor)).order_by(table.c.created_at.desc()).limit(100))
    return {"items": [dict(row) for row in rows.mappings()]}
