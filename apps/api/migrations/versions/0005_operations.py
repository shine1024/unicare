"""Create project operations tables."""

from alembic import op

revision = "0005_operations"
down_revision = "0004_snapshots"


def upgrade():
    op.execute("""
        CREATE TABLE project_contacts (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        name VARCHAR(200) NOT NULL,
        email VARCHAR(254),
        slack_id VARCHAR(40),
        email_verified BOOLEAN DEFAULT false NOT NULL,
        slack_verified BOOLEAN DEFAULT false NOT NULL,
        notify_email BOOLEAN DEFAULT false NOT NULL,
        notify_slack BOOLEAN DEFAULT false NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT ck_contact_email CHECK (NOT notify_email OR (email_verified AND email IS NOT NULL)),
        CONSTRAINT ck_contact_slack CHECK (NOT notify_slack OR (slack_verified AND slack_id IS NOT NULL)),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE voc (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        title VARCHAR(200) NOT NULL,
        summary TEXT NOT NULL,
        source VARCHAR(40) NOT NULL,
        priority VARCHAR(16) NOT NULL,
        state VARCHAR(16) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE proposals (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        voc_id UUID NOT NULL,
        title VARCHAR(200) NOT NULL,
        effect TEXT NOT NULL,
        risk TEXT NOT NULL,
        acceptance TEXT NOT NULL,
        state VARCHAR(16) NOT NULL,
        author VARCHAR(40) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id, voc_id) REFERENCES voc (customer_id, project_id, id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE risk_findings (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        environment_id UUID NOT NULL,
        evidence_id UUID NOT NULL,
        kind VARCHAR(20) NOT NULL,
        severity VARCHAR(16) NOT NULL,
        status VARCHAR(16) NOT NULL,
        rule_id VARCHAR(100) NOT NULL,
        rule_version INTEGER NOT NULL,
        source VARCHAR(500) NOT NULL,
        reason VARCHAR(500) NOT NULL,
        evaluated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, environment_id) REFERENCES environments (customer_id, id),
        UNIQUE (customer_id, project_id, evidence_id, rule_id, rule_version),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id),
        FOREIGN KEY(evidence_id) REFERENCES version_evidence (id)
        )
    """)
    op.execute("""
        CREATE TABLE domain_events (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        kind VARCHAR(40) NOT NULL,
        subject_id UUID NOT NULL,
        payload JSONB NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)
    op.execute("""
        CREATE TABLE notification_deliveries (
        id UUID NOT NULL,
        customer_id UUID NOT NULL,
        project_id UUID NOT NULL,
        event_id UUID NOT NULL,
        contact_id UUID NOT NULL,
        channel VARCHAR(10) NOT NULL,
        status VARCHAR(16) NOT NULL,
        destination VARCHAR(254) NOT NULL,
        attempts INTEGER DEFAULT 0 NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(customer_id, project_id, event_id) REFERENCES domain_events (customer_id, project_id, id),
        UNIQUE (event_id, contact_id, channel),
        FOREIGN KEY(customer_id, project_id) REFERENCES projects (customer_id, id),
        UNIQUE (customer_id, project_id, id),
        FOREIGN KEY(customer_id) REFERENCES customers (id)
        )
    """)


def downgrade():
    op.drop_table("notification_deliveries")
    op.drop_table("domain_events")
    op.drop_table("risk_findings")
    op.drop_table("proposals")
    op.drop_table("voc")
    op.drop_table("project_contacts")
