"""Record every vulnerability watch so a missed or failed check is visible."""

from alembic import op

revision = "0012_watch_runs"
down_revision = "0011_agent_drafts"


def upgrade():
    op.execute("""
        CREATE TABLE watch_runs (
        id UUID NOT NULL,
        since TIMESTAMP WITH TIME ZONE NOT NULL,
        until TIMESTAMP WITH TIME ZONE NOT NULL,
        components JSONB NOT NULL,
        unchecked JSONB NOT NULL,
        candidates JSONB NOT NULL,
        submitted JSONB NOT NULL,
        errors JSONB NOT NULL,
        summary TEXT,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id)
        )
    """)


def downgrade():
    op.drop_table("watch_runs")
