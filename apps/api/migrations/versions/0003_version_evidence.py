"""Store append-only version evidence."""

import sqlalchemy as sa
from alembic import op

revision = "0003_version_evidence"
down_revision = "0002_inventory"


def upgrade():
    op.create_table(
        "version_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Uuid(), nullable=False),
        sa.Column("instance_key", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("raw_version", sa.String(200), nullable=False),
        sa.Column("source", sa.String(500), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id", "asset_id"], ["assets.customer_id", "assets.id"]),
        sa.ForeignKeyConstraint(
            ["customer_id", "component_id"], ["components.customer_id", "components.id"],
        ),
        sa.CheckConstraint(
            "kind IN ('installed','running','declared','resolved','deployed','standard')",
            name="ck_version_evidence_kind",
        ),
        sa.UniqueConstraint(
            "customer_id", "asset_id", "component_id", "instance_key",
            "kind", "observed_at", "raw_version", "source",
        ),
    )
    op.create_index("ix_version_evidence_history", "version_evidence", [
        "customer_id", "asset_id", "component_id", "instance_key",
        "kind", sa.text("observed_at DESC"),
    ])


def downgrade():
    op.drop_table("version_evidence")
