"""Create approval-bound synthetic release rehearsal records."""

from alembic import op

revision = "0007_synthetic_release"
down_revision = "0006_development_approvals"


def upgrade():
    op.execute("""
        CREATE TABLE synthetic_releases (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        commit_sha VARCHAR(40) NOT NULL,
        digest VARCHAR(64) NOT NULL,
        artifact BYTEA NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (customer_id, project_id, commit_sha, digest),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE synthetic_release_approvals (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        release_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        mode VARCHAR(12) NOT NULL,
        subject_hash VARCHAR(64) NOT NULL,
        reviewer VARCHAR(40) NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id, release_id) REFERENCES synthetic_releases (customer_id, project_id, id),
        FOREIGN KEY(customer_id, environment_id) REFERENCES environments (customer_id, id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE synthetic_deployments (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        approval_id UUID NOT NULL,
        release_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        previous_release_id UUID,
        state VARCHAR(16) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id, approval_id) REFERENCES synthetic_release_approvals (customer_id, project_id, id),
        FOREIGN KEY(customer_id, project_id, release_id) REFERENCES synthetic_releases (customer_id, project_id, id),
        FOREIGN KEY(customer_id, project_id, previous_release_id) REFERENCES synthetic_releases (customer_id, project_id, id),
        FOREIGN KEY(customer_id, environment_id) REFERENCES environments (customer_id, id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id),
        UNIQUE (approval_id)
        )
    """)
    op.execute("""
        CREATE TABLE synthetic_deployment_targets (
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        release_id UUID NOT NULL,
        PRIMARY KEY (customer_id, environment_id),
        FOREIGN KEY(customer_id, environment_id) REFERENCES environments (customer_id, id),
        FOREIGN KEY(customer_id, project_id, release_id) REFERENCES synthetic_releases (customer_id, project_id, id)
        )
    """)


def downgrade():
    op.drop_table("synthetic_deployment_targets")
    op.drop_table("synthetic_deployments")
    op.drop_table("synthetic_release_approvals")
    op.drop_table("synthetic_releases")
