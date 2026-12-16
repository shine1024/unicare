"""Separate finishing the work on an action from confirming the installed version."""

from alembic import op

revision = "0009_action_verification"
down_revision = "0008_environment_ledger"


def upgrade():
    op.execute("""
        ALTER TABLE actions
        ADD COLUMN applied_version VARCHAR(200),
        ADD COLUMN worker VARCHAR(200),
        ADD COLUMN worked_at TIMESTAMP WITH TIME ZONE,
        DROP CONSTRAINT ck_action_state,
        ADD CONSTRAINT ck_action_state CHECK (
            state IN ('open','in_progress','verifying','on_hold','done','not_affected')),
        ADD CONSTRAINT ck_action_verifying CHECK (
            state <> 'verifying' OR (applied_version IS NOT NULL AND worker IS NOT NULL AND worked_at IS NOT NULL))
    """)


def downgrade():
    op.execute("UPDATE actions SET state = 'in_progress' WHERE state = 'verifying'")
    op.execute("""
        ALTER TABLE actions
        DROP CONSTRAINT ck_action_verifying,
        DROP CONSTRAINT ck_action_state,
        ADD CONSTRAINT ck_action_state CHECK (state IN ('open','in_progress','on_hold','done','not_affected')),
        DROP COLUMN applied_version,
        DROP COLUMN worker,
        DROP COLUMN worked_at
    """)
