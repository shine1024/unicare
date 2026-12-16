from sqlalchemy import Boolean, LargeBinary, Text, func, text, CheckConstraint, DateTime, Index, Column, ForeignKey, ForeignKeyConstraint, MetaData, String, Table, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

customers = Table(
    "customers", metadata,
    Column("id", Uuid, primary_key=True),
    Column("slug", String(80), nullable=False, unique=True),
    Column("name", String(200), nullable=False),
    Column("internal", Boolean, nullable=False, server_default=text("false")),
)


def scoped_table(name, parent=None, *, environment_scope=False, key="slug"):
    columns = [
        Column("id", Uuid, primary_key=True),
        Column("customer_id", Uuid, ForeignKey("customers.id"), nullable=False),
        Column(key, String(400 if key == "package_key" else 80), nullable=False),
        Column("name", String(200), nullable=False),
        UniqueConstraint("customer_id", "id"),
    ]
    scope = ["customer_id"]
    if parent is not None:
        parent_column = f"{parent.name.removesuffix('s')}_id"
        columns.extend([
            Column(parent_column, Uuid, nullable=False),
            ForeignKeyConstraint(
                ["customer_id", parent_column],
                [f"{parent.name}.customer_id", f"{parent.name}.id"],
            ),
        ])
        scope.append(parent_column)
    columns.append(UniqueConstraint(*scope, key))
    if environment_scope:
        columns.append(UniqueConstraint("customer_id", "environment_id", "id"))
    return Table(name, metadata, *columns)


projects = scoped_table("projects")
projects.append_column(Column("delivery", String(40)))
environments = scoped_table("environments", projects)
services = scoped_table("services", environments, environment_scope=True)
assets = scoped_table("assets", environments, environment_scope=True, key="asset_key")
assets.append_column(Column("note", Text))
components = scoped_table("components", key="package_key")

service_assets = Table(
    "service_assets", metadata,
    Column("customer_id", Uuid, primary_key=True),
    Column("environment_id", Uuid, primary_key=True),
    Column("service_id", Uuid, primary_key=True),
    Column("asset_id", Uuid, primary_key=True),
    ForeignKeyConstraint(
        ["customer_id", "environment_id", "service_id"],
        ["services.customer_id", "services.environment_id", "services.id"],
    ),
    ForeignKeyConstraint(
        ["customer_id", "environment_id", "asset_id"],
        ["assets.customer_id", "assets.environment_id", "assets.id"],
    ),
)

version_evidence = Table(
    "version_evidence", metadata,
    Column("id", Uuid, primary_key=True),
    Column("customer_id", Uuid, nullable=False),
    Column("asset_id", Uuid, nullable=False),
    Column("component_id", Uuid, nullable=False),
    Column("instance_key", String(80), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("raw_version", String(200), nullable=False),
    Column("source", String(500), nullable=False),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["customer_id", "asset_id"], ["assets.customer_id", "assets.id"]),
    ForeignKeyConstraint(
        ["customer_id", "component_id"], ["components.customer_id", "components.id"],
    ),
    CheckConstraint(
        "kind IN ('installed','running','declared','resolved','deployed','standard')",
        name="ck_version_evidence_kind",
    ),
    UniqueConstraint(
        "customer_id", "asset_id", "component_id", "instance_key",
        "kind", "observed_at", "raw_version", "source",
    ),
)

Index("ix_version_evidence_history", version_evidence.c.customer_id, version_evidence.c.asset_id,
      version_evidence.c.component_id, version_evidence.c.instance_key,
      version_evidence.c.kind, version_evidence.c.observed_at.desc())

collector_identities = Table(
    "collector_identities", metadata,
    Column("key_id", String(100), primary_key=True),
    Column("customer_id", Uuid, nullable=False),
    Column("environment_id", Uuid, nullable=False),
    Column("asset_id", Uuid, nullable=False),
    Column("public_key", LargeBinary(32), nullable=False),
    Column("mode", String(10), nullable=False),
    CheckConstraint("mode IN ('agent', 'collector')", name="ck_collector_identity_mode"),
    Column("revoked_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["customer_id", "environment_id", "asset_id"],
        ["assets.customer_id", "assets.environment_id", "assets.id"],
    ),
)

snapshots = Table(
    "snapshots", metadata,
    Column("customer_id", Uuid, ForeignKey("customers.id"), primary_key=True),
    Column("id", Uuid, primary_key=True),
    Column("key_id", String(100), ForeignKey("collector_identities.key_id"), nullable=False),
    Column("digest", String(64), nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
