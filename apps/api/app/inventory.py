from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import Error
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, OperationalError

from . import inventory_model as model
from .local_identity import Identity, identity

router = APIRouter(prefix="/api/v1", tags=["inventory"])


class Entity(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)


class NamedEntity(Entity):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,79}$")


class Asset(Entity):
    asset_key: str = Field(min_length=1, max_length=80)


class Component(Entity):
    package_key: str = Field(min_length=5, max_length=400, pattern=r"^pkg:\S+$")


def transaction(request: Request):
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, detail="database_unavailable")
    try:
        with engine.begin() as connection:
            yield connection
    except OperationalError as exc:
        raise HTTPException(503, detail="database_unavailable") from exc


def lookup(connection, table, id, actor):
    stmt = select(table).where(table.c.id == id)
    if actor.customer_id is not None:
        scope = table.c.id if table is model.customers else table.c.customer_id
        stmt = stmt.where(scope == actor.customer_id)
    row = connection.execute(stmt).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, detail="scope_not_found")
    return row


def create(connection, table, values):
    stmt = insert(table).values(id=uuid4(), **values).returning(*table.c)
    try:
        return dict(connection.execute(stmt).mappings().one())
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(409, detail="duplicate_inventory_key") from exc
        raise


def encode_cursor(id):
    return urlsafe_b64encode(id.bytes).decode().rstrip("=")


def decode_cursor(cursor):
    if cursor is None:
        return None
    try:
        id = UUID(bytes=urlsafe_b64decode(cursor + "=="))
        if encode_cursor(id) != cursor:
            raise ValueError("Non-canonical cursor")
        return id
    except (Error, ValueError) as exc:
        raise HTTPException(422, detail="invalid_cursor") from exc


def page(connection, table, filters, limit, cursor):
    stmt = select(table).filter_by(**filters).order_by(table.c.id).limit(limit + 1)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(table.c.id > after)
    rows = connection.execute(stmt).mappings().all()
    next_cursor = None
    if len(rows) > limit:
        next_cursor = encode_cursor(rows[limit - 1].id)
    return {"items": [dict(row) for row in rows[:limit]], "next_cursor": next_cursor}


@router.get("/customers")
def list_customers(
    limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), connection=Depends(transaction),
):
    filters = {} if actor.customer_id is None else {"id": actor.customer_id}
    return page(connection, model.customers, filters, limit, cursor)


@router.post("/customers", status_code=201)
def create_customer(body: NamedEntity, actor: Identity = Depends(identity), connection=Depends(transaction)):
    if actor.customer_id is not None:
        raise HTTPException(403, detail="insufficient_role")
    return create(connection, model.customers, body.model_dump())


def register_children(parent_path, parent_table, child_path, child_table, parent_fk, body_type):
    path = f"/{parent_path}/{{id}}/{child_path}"

    def scope(connection, id, actor):
        parent = lookup(connection, parent_table, id, actor)
        if parent_table is model.customers:
            return {"customer_id": id}
        return {"customer_id": parent.customer_id, parent_fk: id}

    def list_rows(
        id: UUID, limit: int = Query(50, ge=1, le=200),
        cursor: str | None = Query(None, max_length=22),
        actor: Identity = Depends(identity), connection=Depends(transaction),
    ):
        return page(connection, child_table, scope(connection, id, actor), limit, cursor)

    def create_row(id: UUID, body: body_type, actor: Identity = Depends(identity), connection=Depends(transaction)):
        return create(connection, child_table, {**body.model_dump(), **scope(connection, id, actor)})

    router.add_api_route(path, list_rows, methods=["GET"], name=f"list_{child_path}")
    router.add_api_route(path, create_row, methods=["POST"], status_code=201, name=f"create_{child_path}")


register_children("customers", model.customers, "projects", model.projects, None, NamedEntity)
register_children("projects", model.projects, "environments", model.environments, "project_id", NamedEntity)
register_children("environments", model.environments, "services", model.services, "environment_id", NamedEntity)
register_children("environments", model.environments, "assets", model.assets, "environment_id", Asset)
register_children("customers", model.customers, "components", model.components, None, Component)


@router.put("/services/{id}/assets/{asset_id}", status_code=204)
def bind_asset(id: UUID, asset_id: UUID, actor: Identity = Depends(identity), connection=Depends(transaction)):
    service = lookup(connection, model.services, id, actor)
    asset = lookup(connection, model.assets, asset_id, actor)
    if (service.customer_id, service.environment_id) != (asset.customer_id, asset.environment_id):
        raise HTTPException(404, detail="scope_not_found")
    connection.execute(pg_insert(model.service_assets).values(
        customer_id=service.customer_id, environment_id=service.environment_id,
        service_id=id, asset_id=asset_id,
    ).on_conflict_do_nothing())
    return Response(status_code=204)


@router.get("/services/{id}/assets")
def service_assets(
    id: UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=22),
    actor: Identity = Depends(identity), connection=Depends(transaction),
):
    service = lookup(connection, model.services, id, actor)
    relation = model.service_assets
    stmt = select(model.assets).join(relation, relation.c.asset_id == model.assets.c.id).where(
        relation.c.customer_id == service.customer_id, relation.c.service_id == id,
    ).order_by(model.assets.c.id).limit(limit + 1)
    after = decode_cursor(cursor)
    if after is not None:
        stmt = stmt.where(model.assets.c.id > after)
    rows = connection.execute(stmt).mappings().all()
    return {
        "items": [dict(row) for row in rows[:limit]],
        "next_cursor": encode_cursor(rows[limit - 1].id) if len(rows) > limit else None,
    }
