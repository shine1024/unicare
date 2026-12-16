"""Let one advisory cover every CVE resolved by the same release."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013_related_codes"
down_revision = "0012_watch_runs"


def upgrade():
    op.add_column("advisories", sa.Column("related_codes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")))


def downgrade():
    op.drop_column("advisories", "related_codes")
