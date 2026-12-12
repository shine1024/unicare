import os
from datetime import UTC, datetime, timedelta
from secrets import compare_digest
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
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


def code_targets(scope):
    import json
    from pathlib import Path

    try:
        configured = os.environ.get("UNICARE_ORCHESTRATOR_REPOSITORIES")
        if not configured:
            return {}
        repositories = json.loads(Path(configured).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(503, detail="code_policy_unavailable") from exc
    return {key: policy for key, policy in repositories.items()
            if policy.get("synthetic") is True
            and policy.get("customer_id") == str(scope["customer_id"])
            and policy.get("project_id") == str(scope["project_id"])
            and policy.get("base_sha")}


@router.get("/projects/{id}/code-targets")
def list_code_targets(id: UUID, actor: Identity = Depends(identity), db=Depends(transaction)):
    scope = project_scope(db, id, actor)
    return {"items": [
        {"repository_id": repository, "path": path, "base_sha": policy["base_sha"],
         "providers": policy.get("enabled_providers", [])}
        for repository, policy in code_targets(scope).items() for path in policy.get("shared_python_files", {})
    ]}


class CodePreview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    repository_id: str
    path: str
    provider: str
    task: str = Field(min_length=10, max_length=800)


@router.post("/proposals/{id}/code-preview")
def preview_code(id: UUID, body: CodePreview, actor: Identity = Depends(reviewer), db=Depends(transaction)):
    from pydantic import ValidationError
    from orchestrator.worker import verification_digest

    proposal = lookup(db, model.proposals, id, actor)
    scope = {"customer_id": proposal.customer_id, "project_id": proposal.project_id}
    policy = code_targets(scope).get(body.repository_id, {})
    verification = policy.get("shared_python_files", {}).get(body.path)
    paths = [path for path in policy.get("allowed_paths", []) if body.path.startswith(path)]
    if not verification or not paths or body.provider not in policy.get("enabled_providers", []):
        raise HTTPException(409, detail="code_target_unavailable")
    try:
        spec = WorkSpec(
            **scope, repository_id=body.repository_id, base_sha=policy["base_sha"],
            allowed_paths=[max(paths, key=len)], validation_profile="python_change", provider=body.provider,
            python_change={"path": body.path, "task": body.task, "verification_sha256": verification_digest(verification)},
        )
    except ValidationError as exc:
        raise HTTPException(422, detail="invalid_code_target") from exc
    return {"spec": spec.model_dump(mode="json"), "subject_hash": subject_hash(spec),
            "test_count": len(verification["cases"])}


@router.post("/development-approvals/{id}/run")
def run_approval(id: UUID, request: Request, actor: Identity = Depends(reviewer)):
    import httpx

    from .dispatch_development import dispatch_one, relay_configuration

    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, detail="database_unavailable")
    try:
        base, relay_token, signing_key = relay_configuration()
        review_token = os.environ["UNICARE_ORCHESTRATOR_REVIEW_TOKEN"]
    except (ValueError, KeyError) as exc:
        raise HTTPException(503, detail="orchestrator_unconfigured") from exc
    with engine.connect() as db:
        entry = lookup(db, model.development_approvals, id, actor)
    try:
        with httpx.Client(base_url=base, timeout=3, trust_env=False,
                          headers={"Authorization": f"Bearer {relay_token}"}) as relay:
            dispatch_one(engine, relay, signing_key, approval_id=id)
        with engine.connect() as db:
            entry = lookup(db, model.development_approvals, id, actor)
        if entry.job_id is None:
            raise HTTPException(409, detail=f"dispatch_{entry.dispatch_state}")
        with httpx.Client(base_url=base, timeout=110, trust_env=False,
                          headers={"Authorization": f"Bearer {review_token}"}) as runner:
            result = runner.post(f"/internal/v1/jobs/{entry.job_id}/run")
            result.raise_for_status()
            return result.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, detail="orchestrator_unavailable") from exc


class CodeReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    accepted: bool


@router.post("/development-approvals/{id}/review")
def review_code(id: UUID, body: CodeReview, actor: Identity = Depends(reviewer), db=Depends(transaction)):
    import httpx

    from .dispatch_development import relay_configuration

    approval = lookup(db, model.development_approvals, id, actor)
    if approval.job_id is None:
        raise HTTPException(409, detail="job_not_dispatched")
    try:
        base, relay_token, _ = relay_configuration()
        token = os.environ["UNICARE_ORCHESTRATOR_REVIEW_TOKEN"]
        with httpx.Client(base_url=base, timeout=45, trust_env=False,
                          headers={"Authorization": f"Bearer {token}"}) as client:
            path = f"/internal/v1/jobs/{approval.job_id}"
            status = client.get(path, headers={"Authorization": f"Bearer {relay_token}"})
            status.raise_for_status()
            current_job = status.json()
            if (body.accepted and current_job["state"] in {"completed", "published"}
                    and current_job["revision"] in {body.revision, body.revision + 1, body.revision + 2}):
                job = current_job
            else:
                response = client.post(f"{path}/review", json={
                    "expected_revision": body.revision, "accepted": body.accepted,
                })
                response.raise_for_status()
                job = response.json()
            if body.accepted and job["state"] == "completed":
                response = client.post(f"{path}/publish-local", params={"expected_revision": job["revision"]})
                response.raise_for_status()
                job = response.json()
            return job
    except httpx.HTTPStatusError as exc:
        raise HTTPException(409 if exc.response.status_code == 409 else 503,
                            detail="orchestrator_review_failed") from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, detail="orchestrator_unavailable") from exc
