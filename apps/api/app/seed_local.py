"""Load synthetic tenants into the opt-in loopback development database."""

import os

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from .config import database_url
from .inventory_model import customers
from .local_identity import CUSTOMER_A, CUSTOMER_B


def main():
    url = database_url()
    if os.environ.get("UNICARE_LOCAL_AUTH") != "1" or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Synthetic seed requires opt-in local auth and a loopback database")
    engine = create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(insert(customers).values([
                {"id": CUSTOMER_A, "slug": "fixture-a", "name": "가상 고객 A"},
                {"id": CUSTOMER_B, "slug": "fixture-b", "name": "가상 고객 B"},
            ]).on_conflict_do_nothing())
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
