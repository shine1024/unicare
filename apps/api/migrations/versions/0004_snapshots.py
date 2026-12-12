"""Create collector keys and the snapshot journal."""

from alembic import op

revision = "0004_snapshots"
down_revision = "0003_version_evidence"


def upgrade():
    op.execute("""
        CREATE TABLE collector_identities (
        key_id VARCHAR(100) NOT NULL,
        customer_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        asset_id UUID NOT NULL,
        public_key BYTEA NOT NULL,
        mode VARCHAR(10) NOT NULL,
        CONSTRAINT ck_collector_identity_mode CHECK (mode IN ('agent', 'collector')),
        revoked_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (key_id),
        FOREIGN KEY(customer_id, environment_id, asset_id) REFERENCES assets (customer_id, environment_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE snapshots (
        customer_id UUID NOT NULL,
        id UUID NOT NULL,
        key_id VARCHAR(100) NOT NULL,
        digest VARCHAR(64) NOT NULL,
        payload JSONB NOT NULL,
        received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (customer_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id),
        FOREIGN KEY(key_id) REFERENCES collector_identities (key_id)
        )
    """)


def downgrade():
    op.drop_table("snapshots")
    op.drop_table("collector_identities")
