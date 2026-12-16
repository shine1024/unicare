"""Hold agent submissions until a person reviews them."""

from alembic import op

revision = "0011_agent_drafts"
down_revision = "0010_advisories"


def upgrade():
    op.execute("""
        CREATE TABLE agent_drafts (
        id UUID NOT NULL,
        kind VARCHAR(20) NOT NULL,
        title VARCHAR(200) NOT NULL,
        report TEXT NOT NULL,
        questions JSONB NOT NULL,
        payload JSONB NOT NULL,
        state VARCHAR(16) NOT NULL,
        review_note VARCHAR(1000),
        result JSONB,
        reviewed_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_agent_draft_kind CHECK (kind IN ('advisory','action_result','version_change')),
        CONSTRAINT ck_agent_draft_state CHECK (state IN ('pending','approved','rejected')),
        CONSTRAINT ck_agent_draft_reviewed CHECK ((state = 'pending') = (reviewed_at IS NULL))
        )
    """)


def downgrade():
    op.drop_table("agent_drafts")
