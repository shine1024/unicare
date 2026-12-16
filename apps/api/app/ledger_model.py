from sqlalchemy import (
    Table, Text,
    CheckConstraint, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint, Uuid, select, text,
)

from sqlalchemy.dialects.postgresql import JSONB

from .inventory_model import metadata
from .operations_model import entity, stamp


# Advisories describe public vulnerabilities, so every customer reads the same record.
advisories = Table(
    "advisories", metadata, Column("id", Uuid, primary_key=True),
    Column("code", String(100), nullable=False, unique=True), Column("alias", String(200)),
    Column("component", String(200), nullable=False), Column("severity", String(200)),
    Column("summary", Text, nullable=False), Column("criteria", Text),
    Column("ranges", JSONB, nullable=False), Column("unaffected_lines", JSONB, nullable=False),
    Column("remediation", Text, nullable=False), Column("mitigation", Text),
    Column("source", Text, nullable=False), Column("note", Text),
    Column("received_on", Date, nullable=False), stamp(),
    Column("related_codes", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
)


# A submission can span customers, so only staff and the agent role may read it.
agent_drafts = Table(
    "agent_drafts", metadata, Column("id", Uuid, primary_key=True),
    Column("kind", String(20), nullable=False), Column("title", String(200), nullable=False),
    Column("report", Text, nullable=False), Column("questions", JSONB, nullable=False),
    Column("payload", JSONB, nullable=False), Column("state", String(16), nullable=False),
    Column("review_note", String(1000)), Column("result", JSONB),
    Column("reviewed_at", DateTime(timezone=True)), stamp(),
    CheckConstraint("kind IN ('advisory','action_result','version_change')", name="ck_agent_draft_kind"),
    CheckConstraint("state IN ('pending','approved','rejected')", name="ck_agent_draft_state"),
    CheckConstraint("(state = 'pending') = (reviewed_at IS NULL)", name="ck_agent_draft_reviewed"),
)


def awaiting_review():
    """Codes the agent registered that nobody has reviewed yet."""
    table = agent_drafts
    return select(table.c.payload["code"].astext).where(table.c.kind == "advisory", table.c.state == "pending")


watch_runs = Table(
    "watch_runs", metadata, Column("id", Uuid, primary_key=True),
    Column("since", DateTime(timezone=True), nullable=False), Column("until", DateTime(timezone=True), nullable=False),
    Column("components", JSONB, nullable=False), Column("unchecked", JSONB, nullable=False),
    Column("candidates", JSONB, nullable=False), Column("submitted", JSONB, nullable=False),
    Column("errors", JSONB, nullable=False), Column("summary", Text), stamp(),
)


def target_columns():
    return (
        Column("environment_id", Uuid, nullable=False), Column("asset_id", Uuid, nullable=False),
        Column("component_id", Uuid, nullable=False), Column("instance_key", String(80), nullable=False),
    )


def target_constraints():
    return (
        ForeignKeyConstraint(["customer_id", "environment_id", "asset_id"],
                             ["assets.customer_id", "assets.environment_id", "assets.id"]),
        ForeignKeyConstraint(["customer_id", "component_id"], ["components.customer_id", "components.id"]),
    )


actions = entity(
    "actions", *target_columns(),
    Column("advisory", String(100), nullable=False),
    Column("before_version", String(200), nullable=False),
    Column("target_version", String(200)),
    Column("assignee", String(200)), Column("due_on", Date),
    Column("state", String(16), nullable=False), Column("note", String(500)),
    Column("applied_version", String(200)), Column("worker", String(200)),
    Column("worked_at", DateTime(timezone=True)),
    Column("closed_at", DateTime(timezone=True)), stamp(),
    constraints=(
        *target_constraints(),
        CheckConstraint("state IN ('open','in_progress','verifying','on_hold','done','not_affected')", name="ck_action_state"),
        CheckConstraint("state <> 'verifying' OR (applied_version IS NOT NULL AND worker IS NOT NULL "
                        "AND worked_at IS NOT NULL)", name="ck_action_verifying"),
        CheckConstraint("(state IN ('done','not_affected')) = (closed_at IS NOT NULL)", name="ck_action_closed"),
        UniqueConstraint("customer_id", "asset_id", "component_id", "instance_key", "advisory"),
    ),
)

version_changes = entity(
    "version_changes", *target_columns(),
    Column("action_id", Uuid, unique=True),
    Column("evidence_id", Uuid, ForeignKey("version_evidence.id"), nullable=False, unique=True),
    Column("before_version", String(200), nullable=False), Column("after_version", String(200), nullable=False),
    Column("reason", String(500), nullable=False), Column("worker", String(200), nullable=False),
    Column("verification", String(500), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
    constraints=(
        *target_constraints(),
        ForeignKeyConstraint(["customer_id", "project_id", "action_id"],
                             ["actions.customer_id", "actions.project_id", "actions.id"]),
    ),
)

Index("ix_version_changes_recent", version_changes.c.changed_at.desc(), version_changes.c.id.desc())
