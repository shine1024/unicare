"""Load synthetic tenants into the opt-in loopback development database."""

import os
from datetime import UTC, datetime
from uuid import UUID, uuid5

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from .config import database_url
from .inventory_model import assets, components, customers, environments, projects, service_assets, services, version_evidence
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
            project_id = UUID("ecd83749-2bad-4491-99d3-09ffe71dc063")
            environment_id = UUID("50e6751d-816a-44e4-b5a5-a0951d22a477")
            asset_id = UUID("d5a087ed-a3bd-4ad7-87fa-f907489352ae")
            connection.execute(insert(projects).values(
                id=project_id, customer_id=CUSTOMER_A, name="가상 프로젝트", slug="demo",
            ).on_conflict_do_nothing())
            connection.execute(insert(environments).values(
                id=environment_id, project_id=project_id, customer_id=CUSTOMER_A,
                name="테스트 환경", slug="test",
            ).on_conflict_do_nothing())
            connection.execute(insert(assets).values(
                id=asset_id, environment_id=environment_id, customer_id=CUSTOMER_A,
                name="예시 서비스 서버", asset_key="example-host",
            ).on_conflict_do_nothing())
            service_id = uuid5(environment_id, "example-service")
            connection.execute(insert(services).values(
                id=service_id, environment_id=environment_id, customer_id=CUSTOMER_A,
                name="예시 서비스", slug="example-service",
            ).on_conflict_do_nothing())
            connection.execute(insert(service_assets).values(
                customer_id=CUSTOMER_A, environment_id=environment_id, service_id=service_id, asset_id=asset_id,
            ).on_conflict_do_nothing())
            component_id = uuid5(asset_id, "example-service")
            connection.execute(insert(components).values(
                id=component_id, customer_id=CUSTOMER_A,
                name="예시 서비스", package_key="pkg:generic/example-service",
            ).on_conflict_do_nothing())
            now = datetime.now(UTC)
            versions = {
                "installed": "1.2.1", "running": "1.2.0", "declared": "1.2.1",
                "resolved": "1.2.1", "deployed": "1.2.0", "standard": "1.2.1",
            }
            connection.execute(insert(version_evidence).values([
                {
                    "id": uuid5(component_id, kind), "customer_id": CUSTOMER_A,
                    "asset_id": asset_id, "component_id": component_id,
                    "instance_key": "example-service-1", "kind": kind,
                    "raw_version": version, "source": f"fixture:{kind}", "observed_at": now,
                }
                for kind, version in versions.items()
            ]).on_conflict_do_nothing())
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
