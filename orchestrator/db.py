import os

from sqlalchemy import (
    Column, DateTime, ForeignKey, Integer, MetaData, String, Table, Text, UniqueConstraint,
    Uuid, create_engine, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url

metadata = MetaData()
jobs = Table(
    "jobs", metadata,
    Column("id", Uuid, primary_key=True), Column("approval_id", Uuid, nullable=False, unique=True),
    Column("envelope", JSONB, nullable=False), Column("state", String(30), nullable=False),
    Column("revision", Integer, nullable=False), Column("attempt", Integer, nullable=False),
    Column("lease", Uuid), Column("lease_until", DateTime(timezone=True)),
    Column("ready_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("result", JSONB), Column("error", String(100)),
)
attempts = Table(
    "attempts", metadata,
    Column("id", Uuid, primary_key=True),
    Column("job_id", Uuid, ForeignKey("jobs.id"), nullable=False),
    Column("number", Integer, nullable=False),
    Column("state", String(30), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True)),
    UniqueConstraint("job_id", "number"),
)
audit = Table(
    "audit_events", metadata,
    Column("id", Uuid, primary_key=True),
    Column("job_id", Uuid, ForeignKey("jobs.id"), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("event", String(40), nullable=False),
    Column("actor", String(40), nullable=False),
    Column("detail", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("job_id", "revision"),
)


def engine():
    url = make_url(os.environ["UNICARE_ORCHESTRATOR_DB"])
    if url.drivername != "postgresql+psycopg" or not url.database:
        raise ValueError("Orchestrator requires a separate PostgreSQL database")
    product = os.environ.get("UNICARE_DATABASE_URL")
    if product:
        product_url = make_url(product)
        if product_url.database == url.database:
            raise ValueError("Product and Orchestrator databases must be different")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 2})
