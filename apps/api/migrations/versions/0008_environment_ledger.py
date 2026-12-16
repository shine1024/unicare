"""Track remediation actions and version changes against installed evidence."""

from alembic import op

revision = "0008_environment_ledger"
down_revision = "0007_synthetic_release"


def upgrade():
    op.execute("""
        CREATE TABLE actions (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        asset_id UUID NOT NULL,
        component_id UUID NOT NULL,
        instance_key VARCHAR(80) NOT NULL,
        advisory VARCHAR(100) NOT NULL,
        before_version VARCHAR(200) NOT NULL,
        target_version VARCHAR(200),
        assignee VARCHAR(200),
        due_on DATE,
        state VARCHAR(16) NOT NULL,
        note VARCHAR(500),
        closed_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id) REFERENCES customers (id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        FOREIGN KEY(customer_id, environment_id, asset_id) REFERENCES assets (customer_id, environment_id, id),
        FOREIGN KEY(customer_id, component_id) REFERENCES components (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        UNIQUE (customer_id, asset_id, component_id, instance_key, advisory),
        CONSTRAINT ck_action_state CHECK (state IN ('open','in_progress','on_hold','done','not_affected')),
        CONSTRAINT ck_action_closed CHECK ((state IN ('done','not_affected')) = (closed_at IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE TABLE version_changes (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        asset_id UUID NOT NULL,
        component_id UUID NOT NULL,
        instance_key VARCHAR(80) NOT NULL,
        action_id UUID,
        evidence_id UUID NOT NULL,
        before_version VARCHAR(200) NOT NULL,
        after_version VARCHAR(200) NOT NULL,
        reason VARCHAR(500) NOT NULL,
        worker VARCHAR(200) NOT NULL,
        verification VARCHAR(500) NOT NULL,
        changed_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id) REFERENCES customers (id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        FOREIGN KEY(customer_id, environment_id, asset_id) REFERENCES assets (customer_id, environment_id, id),
        FOREIGN KEY(customer_id, component_id) REFERENCES components (customer_id, id),
        FOREIGN KEY(customer_id, project_id, action_id) REFERENCES actions (customer_id, project_id, id),
        FOREIGN KEY(evidence_id) REFERENCES version_evidence (id),
        UNIQUE (customer_id, project_id, id),
        UNIQUE (action_id),
        UNIQUE (evidence_id)
        )
    """)
    op.execute("CREATE INDEX ix_version_changes_recent ON version_changes (changed_at DESC, id DESC)")


def downgrade():
    op.drop_table("version_changes")
    op.drop_table("actions")
