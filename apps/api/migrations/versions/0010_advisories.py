"""Register advisories once and keep the ledger attributes needed to assess them."""

from alembic import op

revision = "0010_advisories"
down_revision = "0009_action_verification"


def upgrade():
    op.execute("ALTER TABLE customers ADD COLUMN internal BOOLEAN DEFAULT false NOT NULL")
    op.execute("ALTER TABLE projects ADD COLUMN delivery VARCHAR(40)")
    op.execute("ALTER TABLE assets ADD COLUMN note TEXT")
    op.execute("""
        CREATE TABLE advisories (
        id UUID NOT NULL,
        code VARCHAR(100) NOT NULL,
        alias VARCHAR(200),
        component VARCHAR(200) NOT NULL,
        severity VARCHAR(200),
        summary TEXT NOT NULL,
        criteria TEXT,
        ranges JSONB NOT NULL,
        unaffected_lines JSONB NOT NULL,
        remediation TEXT NOT NULL,
        mitigation TEXT,
        source TEXT NOT NULL,
        note TEXT,
        received_on DATE NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (code)
        )
    """)


def downgrade():
    op.drop_table("advisories")
    op.execute("ALTER TABLE assets DROP COLUMN note")
    op.execute("ALTER TABLE projects DROP COLUMN delivery")
    op.execute("ALTER TABLE customers DROP COLUMN internal")
