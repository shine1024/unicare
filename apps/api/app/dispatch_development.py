"""Relay an approval-bound request to the local Orchestrator."""

import os
from datetime import UTC, datetime
from urllib.parse import urlparse
from uuid import UUID

import httpx
from sqlalchemy import create_engine, select, update

from unicare_workflow.contracts import ApprovedJob, sign

from .config import database_url
from .operations_model import development_approvals


def dispatch_one(db, client, signing_key, approval_id=None):
    table = development_approvals
    with db.begin() as connection:
        statement = select(table).where(table.c.dispatch_state == "pending")
        if approval_id is not None:
            statement = statement.where(table.c.id == approval_id)
        row = connection.execute(statement.order_by(table.c.created_at).limit(1).with_for_update(skip_locked=True)).mappings().one_or_none()
        if row is None:
            return None
        job = ApprovedJob.model_validate(row["envelope"])
        count = row["dispatch_attempts"] + 1
        state, job_id = "pending", None
        if job.expires_at <= datetime.now(UTC):
            state = "expired"
        else:
            try:
                response = client.post("/internal/v1/jobs", json=job.model_dump(mode="json"),
                                       headers={"X-UniCARE-Signature": sign(job, signing_key)})
                if response.status_code == 202:
                    job_id = UUID(response.json()["id"])
                    state = "dispatched"
                elif 400 <= response.status_code < 500 and response.status_code != 429:
                    state = "rejected"
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass
            if state == "pending" and count >= 3:
                state = "needs_reconciliation"
        connection.execute(update(table).where(table.c.id == row["id"]).values(
            dispatch_state=state, dispatch_attempts=count, job_id=job_id,
        ))
        return state


def relay_configuration():
    base = os.environ["UNICARE_ORCHESTRATOR_URL"]
    target = urlparse(base)
    if target.scheme != "http" or target.hostname not in {"127.0.0.1", "::1", "localhost"} or target.username or target.path not in {"", "/"}:
        raise ValueError("P3 relay is restricted to the local Orchestrator")
    token, signing_key = os.environ["UNICARE_ORCHESTRATOR_TOKEN"], os.environ["UNICARE_WORKFLOW_SIGNING_KEY"]
    if len(token) < 24 or len(signing_key) < 32 or token == signing_key:
        raise ValueError("Distinct local relay credentials are required")
    return base, token, signing_key


def main():
    base, token, signing_key = relay_configuration()
    db = create_engine(database_url())
    try:
        with httpx.Client(base_url=base, timeout=3, headers={"Authorization": f"Bearer {token}"}, trust_env=False) as client:
            print(dispatch_one(db, client, signing_key) or "no_pending_approval")
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
