"""Create tenant-scoped inventory tables."""

from alembic import op

from sqlalchemy import Column, ForeignKey, ForeignKeyConstraint, MetaData, String, Table, UniqueConstraint, Uuid

metadata = MetaData()

customers = Table(
    "customers", metadata,
    Column("id", Uuid, primary_key=True),
    Column("slug", String(80), nullable=False, unique=True),
    Column("name", String(200), nullable=False),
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
environments = scoped_table("environments", projects)
services = scoped_table("services", environments, environment_scope=True)
assets = scoped_table("assets", environments, environment_scope=True, key="asset_key")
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


revision = "0002_inventory"
down_revision = "0001_baseline"


def upgrade():
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
