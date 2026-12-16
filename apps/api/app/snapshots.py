from base64 import b64decode
from binascii import Error
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as model
from .inventory import transaction
from .local_identity import bearer, identity
from .versions import Evidence, VersionKind, record_evidence

router = APIRouter(prefix="/api/v1", tags=["snapshots"])
MAX_BODY = 1_000_000


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Envelope(Input):
    schema_version: Literal[1]
    key_id: str = Field(min_length=1, max_length=100)
    payload_b64: str
    signature_b64: str


class Observation(Input):
    component_key: str = Field(min_length=5, max_length=200, pattern=r"^pkg:\S+$")
    # The ledger's name for the component (JDK, Tomcat, OS), so collected versions land in the same row.
    component_name: str | None = Field(None, min_length=1, max_length=200)
    instance_key: str = Field(min_length=1, max_length=80)
    version_type: Literal["installed", "running"]
    raw_version: str = Field(min_length=1, max_length=200)
    source: str = Field(min_length=1, max_length=500)


class Snapshot(Input):
    snapshot_id: UUID
    # A registered key belongs to one asset, so an installed collector need not know internal IDs.
    customer_id: UUID | None = None
    environment_id: UUID | None = None
    asset_id: UUID | None = None
    observed_at: AwareDatetime
    mode: Literal["collector", "agent"]
    observations: list[Observation] = Field(max_length=1000)
    probe_errors: list[str] = Field(max_length=100)


async def read_envelope(request: Request) -> Envelope:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, detail="snapshot_too_large")
        body.extend(chunk)
    try:
        return Envelope.model_validate_json(bytes(body))
    except ValidationError as exc:
        raise HTTPException(422, detail="invalid_snapshot_envelope") from exc


def verify_payload(envelope, public_key):
    try:
        raw = b64decode(envelope.payload_b64, validate=True)
        signature = b64decode(envelope.signature_b64, validate=True)
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, raw)
    except (Error, ValueError, InvalidSignature) as exc:
        raise HTTPException(403, detail="invalid_snapshot_signature") from exc
    try:
        return raw, Snapshot.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, detail="invalid_snapshot_payload") from exc


def component_id(connection, customer_id, asset_id, package_key, name=None):
    components, evidence = model.components, model.version_evidence
    if name is not None:
        # A customer may hold several components named JDK; prefer the one this asset already reports.
        on_asset = select(evidence.c.id).where(
            evidence.c.asset_id == asset_id, evidence.c.component_id == components.c.id).exists()
        found = connection.execute(select(components.c.id).where(
            components.c.customer_id == customer_id, func.lower(components.c.name) == name.lower(),
        ).order_by(on_asset.desc(), components.c.package_key).limit(1)).scalar_one_or_none()
        if found is not None:
            return found
    connection.execute(insert(components).values(
        id=uuid4(), customer_id=customer_id, package_key=package_key, name=name or package_key,
    ).on_conflict_do_nothing(index_elements=["customer_id", "package_key"]))
    return connection.execute(select(components.c.id).filter_by(
        customer_id=customer_id, package_key=package_key,
    )).scalar_one()


@router.post("/inventory/snapshots", status_code=201, responses={200: {"description": "Already imported"}})
def ingest(
    request: Request, response: Response, envelope: Envelope = Depends(read_envelope),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    connection=Depends(transaction),
):
    keys = model.collector_identities
    key = connection.execute(
        select(keys).where(keys.c.key_id == envelope.key_id).with_for_update(read=True)
    ).mappings().one_or_none()
    if key is None or key.revoked_at is not None:
        raise HTTPException(403, detail="invalid_snapshot_key")
    raw, snapshot = verify_payload(envelope, key.public_key)
    if snapshot.mode != key.mode:
        raise HTTPException(403, detail="invalid_snapshot_mode")
    if snapshot.mode == "collector":
        identity(request, credentials).require(key.customer_id)
    claimed = (snapshot.customer_id, snapshot.environment_id, snapshot.asset_id)
    if claimed != (None, None, None) and claimed != (key.customer_id, key.environment_id, key.asset_id):
        raise HTTPException(404, detail="scope_not_found")
    if snapshot.observed_at > datetime.now(UTC) + timedelta(minutes=5):
        raise HTTPException(422, detail="observation_in_future")
    digest = sha256(raw).hexdigest()
    journal = model.snapshots
    inserted = connection.execute(insert(journal).values(
        customer_id=key.customer_id, id=snapshot.snapshot_id,
        key_id=key.key_id, digest=digest, payload=snapshot.model_dump(mode="json"),
    ).on_conflict_do_nothing().returning(journal.c.id)).scalar_one_or_none()
    if inserted is None:
        stored = connection.execute(select(journal.c.digest).filter_by(
            customer_id=key.customer_id, id=snapshot.snapshot_id,
        )).scalar_one()
        if stored != digest:
            raise HTTPException(409, detail="snapshot_digest_conflict")
        response.status_code = 200
        return {"snapshot_id": snapshot.snapshot_id}

    asset = connection.execute(select(model.assets).filter_by(id=key.asset_id)).one()
    # Consistent key order prevents concurrent snapshots from taking the component locks in reverse order.
    for entry in sorted(snapshot.observations, key=lambda item: (item.component_key, item.instance_key, item.version_type, item.raw_version, item.source)):
        record_evidence(connection, asset, Evidence(
            component_id=component_id(connection, key.customer_id, key.asset_id, entry.component_key, entry.component_name),
            instance_key=entry.instance_key, kind=VersionKind(entry.version_type),
            raw_version=entry.raw_version, source=entry.source, observed_at=snapshot.observed_at,
        ))
    return {"snapshot_id": snapshot.snapshot_id}
