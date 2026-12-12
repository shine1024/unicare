from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint,
    Integer, LargeBinary, String, Table, Text, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from .inventory_model import metadata


def entity(name, *columns, fallback_scope="projects", constraints=()):
    return Table(
        name, metadata, Column("id", Uuid, primary_key=True),
        Column("customer_id", Uuid, ForeignKey("customers.id"), nullable=False),
        Column("project_id", Uuid, nullable=False),
        ForeignKeyConstraint(["customer_id", "project_id"], [f"{fallback_scope}.customer_id", f"{fallback_scope}.id"]),
        UniqueConstraint("customer_id", "project_id", "id"),
        *columns, *constraints,
    )


def stamp(name="created_at"):
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


contacts = entity(
    "project_contacts", Column("name", String(200), nullable=False),
    Column("email", String(254)), Column("slack_id", String(40)),
    Column("email_verified", Boolean, nullable=False, server_default=text("false")),
    Column("slack_verified", Boolean, nullable=False, server_default=text("false")),
    Column("notify_email", Boolean, nullable=False, server_default=text("false")),
    Column("notify_slack", Boolean, nullable=False, server_default=text("false")),
    constraints=(
        CheckConstraint("NOT notify_email OR (email_verified AND email IS NOT NULL)", name="ck_contact_email"),
        CheckConstraint("NOT notify_slack OR (slack_verified AND slack_id IS NOT NULL)", name="ck_contact_slack"),
    ),
)

voc = entity(
    "voc", Column("title", String(200), nullable=False), Column("summary", Text, nullable=False),
    Column("source", String(40), nullable=False), Column("priority", String(16), nullable=False),
    Column("state", String(16), nullable=False), stamp(),
)

proposals = entity(
    "proposals", Column("voc_id", Uuid, nullable=False), Column("title", String(200), nullable=False),
    Column("effect", Text, nullable=False), Column("risk", Text, nullable=False),
    Column("acceptance", Text, nullable=False), Column("state", String(16), nullable=False),
    Column("author", String(40), nullable=False), stamp(),
    constraints=(ForeignKeyConstraint(
        ["customer_id", "project_id", "voc_id"], ["voc.customer_id", "voc.project_id", "voc.id"],
    ),),
)

risks = entity(
    "risk_findings", Column("environment_id", Uuid, nullable=False),
    Column("evidence_id", Uuid, ForeignKey("version_evidence.id"), nullable=False),
    Column("kind", String(20), nullable=False), Column("severity", String(16), nullable=False),
    Column("status", String(16), nullable=False), Column("rule_id", String(100), nullable=False),
    Column("rule_version", Integer, nullable=False), Column("source", String(500), nullable=False),
    Column("reason", String(500), nullable=False), stamp("evaluated_at"),
    constraints=(
        ForeignKeyConstraint(["customer_id", "environment_id"], ["environments.customer_id", "environments.id"]),
        UniqueConstraint("customer_id", "project_id", "evidence_id", "rule_id", "rule_version"),
    ),
)

events = entity(
    "domain_events", Column("kind", String(40), nullable=False),
    Column("subject_id", Uuid, nullable=False), Column("payload", JSONB, nullable=False), stamp(),
)

deliveries = entity(
    "notification_deliveries", Column("event_id", Uuid, nullable=False),
    Column("contact_id", Uuid, nullable=False), Column("channel", String(10), nullable=False),
    Column("status", String(16), nullable=False), Column("destination", String(254), nullable=False),
    Column("attempts", Integer, nullable=False, server_default=text("0")), stamp(),
    constraints=(
        ForeignKeyConstraint(["customer_id", "project_id", "event_id"],
                             ["domain_events.customer_id", "domain_events.project_id", "domain_events.id"]),
        UniqueConstraint("event_id", "contact_id", "channel"),
    ),
)

development_approvals = entity(
    "development_approvals", Column("proposal_id", Uuid, nullable=False),
    Column("reviewer", String(40), nullable=False),
    Column("subject_hash", String(64), nullable=False),
    Column("envelope", JSONB, nullable=False),
    Column("dispatch_state", String(16), nullable=False),
    Column("job_id", Uuid),
    Column("dispatch_attempts", Integer, nullable=False, server_default=text("0")), stamp(),
    constraints=(
        ForeignKeyConstraint(
            ["customer_id", "project_id", "proposal_id"],
            ["proposals.customer_id", "proposals.project_id", "proposals.id"],
        ),
        UniqueConstraint("proposal_id"),
    ),
)

releases = entity(
    "synthetic_releases", Column("commit_sha", String(40), nullable=False),
    Column("digest", String(64), nullable=False), Column("artifact", LargeBinary, nullable=False), stamp(),
    constraints=(UniqueConstraint("customer_id", "project_id", "commit_sha", "digest"),),
)

release_approvals = entity(
    "synthetic_release_approvals", Column("release_id", Uuid, nullable=False),
    Column("environment_id", Uuid, nullable=False),
    Column("mode", String(12), nullable=False),
    Column("subject_hash", String(64), nullable=False),
    Column("reviewer", String(40), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False), stamp(),
    constraints=(
        ForeignKeyConstraint(["customer_id", "project_id", "release_id"],
                             ["synthetic_releases.customer_id", "synthetic_releases.project_id", "synthetic_releases.id"]),
        ForeignKeyConstraint(["customer_id", "environment_id"], ["environments.customer_id", "environments.id"]),
    ),
)

deployments = entity(
    "synthetic_deployments", Column("approval_id", Uuid, nullable=False, unique=True),
    Column("release_id", Uuid, nullable=False),
    Column("environment_id", Uuid, nullable=False),
    Column("previous_release_id", Uuid),
    Column("state", String(16), nullable=False), stamp(),
    constraints=(
        ForeignKeyConstraint(["customer_id", "project_id", "approval_id"],
                             ["synthetic_release_approvals.customer_id", "synthetic_release_approvals.project_id", "synthetic_release_approvals.id"]),
        ForeignKeyConstraint(["customer_id", "project_id", "release_id"],
                             ["synthetic_releases.customer_id", "synthetic_releases.project_id", "synthetic_releases.id"]),
        ForeignKeyConstraint(["customer_id", "project_id", "previous_release_id"],
                             ["synthetic_releases.customer_id", "synthetic_releases.project_id", "synthetic_releases.id"]),
        ForeignKeyConstraint(["customer_id", "environment_id"], ["environments.customer_id", "environments.id"]),
    ),
)

deployment_targets = Table(
    "synthetic_deployment_targets", metadata,
    Column("customer_id", Uuid, primary_key=True),
    Column("project_id", Uuid, nullable=False),
    Column("environment_id", Uuid, primary_key=True),
    Column("release_id", Uuid, nullable=False),
    ForeignKeyConstraint(["customer_id", "environment_id"], ["environments.customer_id", "environments.id"]),
    ForeignKeyConstraint(["customer_id", "project_id", "release_id"],
                         ["synthetic_releases.customer_id", "synthetic_releases.project_id", "synthetic_releases.id"]),
)
