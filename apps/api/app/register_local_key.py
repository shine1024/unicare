"""Register a public collector key for an existing synthetic asset."""

import argparse
import os
from pathlib import Path
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert

from .config import database_url
from .inventory_model import assets, collector_identities


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["agent", "collector"])
    parser.add_argument("key_id")
    parser.add_argument("asset_id", type=UUID)
    parser.add_argument("public_key", type=Path)
    args = parser.parse_args()
    url = database_url()
    if os.environ.get("UNICARE_LOCAL_AUTH") != "1" or url.host not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Key registration requires opt-in local auth and a loopback database")
    public_key = args.public_key.read_bytes()
    if len(public_key) != 32 or not 1 <= len(args.key_id) <= 100:
        parser.error("Expected a 32-byte Ed25519 public key and a valid key ID")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            asset = connection.execute(select(assets).filter_by(id=args.asset_id)).one_or_none()
            if asset is None:
                parser.error("Asset was not found")
            created = connection.execute(insert(collector_identities).values(
                key_id=args.key_id, customer_id=asset.customer_id, environment_id=asset.environment_id,
                asset_id=asset.id, public_key=public_key, mode=args.mode,
            ).on_conflict_do_nothing().returning(collector_identities.c.key_id)).scalar_one_or_none()
            if created is None:
                parser.error("Key ID already exists")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
