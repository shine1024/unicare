"""Create approval-bound development dispatch records."""

from alembic import op

revision = "0006_development_approvals"
down_revision = "0005_operations"


def upgrade():
    op.execute("""
        CREATE TABLE development_approvals (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        proposal_id UUID NOT NULL,
        reviewer VARCHAR(40) NOT NULL,
        subject_hash VARCHAR(64) NOT NULL,
        envelope JSONB NOT NULL,
        dispatch_state VARCHAR(16) NOT NULL,
        job_id UUID,
        dispatch_attempts INTEGER DEFAULT 0 NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id, proposal_id) REFERENCES proposals (customer_id, project_id, id),
        UNIQUE (proposal_id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)


def downgrade():
    op.drop_table("development_approvals")
