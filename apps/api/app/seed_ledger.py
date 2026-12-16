"""Load a synthetic multi-customer ledger into the opt-in loopback development database."""

from datetime import UTC, datetime
from uuid import uuid5

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as inv, ledger_model as model
from .config import database_url
from .local_identity import CUSTOMER_A, CUSTOMER_B
from .seed_local import main as seed_local

ADVISORY = "CVE-0000-0001"
ENVIRONMENTS = [
    (CUSTOMER_A, "결재 서비스", "개발", {"OS": "Windows 11", "JDK": "Temurin 21.0.10+7", "Tomcat": "11.0.21", "DB": "MariaDB 11.3.2"}),
    (CUSTOMER_A, "결재 서비스", "운영", {"OS": "Linux", "JDK": "Temurin 21.0.10+7", "Tomcat": "11.0.21", "DB": "MariaDB 11.8.8"}),
    (CUSTOMER_A, "결재 서비스 CI", "운영", {"OS": "Linux", "JDK": "OpenJDK 11.0.2", "Jenkins": "2.462"}),
    (CUSTOMER_B, "모바일 API", "개발", {"OS": "Windows 11", "JDK": "OpenJDK 21.0.6", "DB": "MariaDB 11.3.2"}),
    (CUSTOMER_B, "모바일 API", "운영", {"OS": "Linux", "JDK": "OpenJDK 21.0.6", "DB": "MariaDB 11.8.8"}),
    (CUSTOMER_B, "그룹웨어", "운영", {"OS": "Linux", "JDK": "Corretto 1.8.0_422", "Tomcat": "9.0.83", "DB": "MariaDB 10.11.16"}),
]


def main():
    seed_local()  # Also enforces the opt-in and loopback checks.
    engine = create_engine(database_url())
    now = datetime.now(UTC)
    try:
        with engine.begin() as db:
            def add(table, id, **values):
                db.execute(insert(table).values(id=id, **values).on_conflict_do_nothing())
                return id

            for customer, project_name, environment_name, versions in ENVIRONMENTS:
                project = uuid5(customer, f"ledger:{project_name}")
                environment = uuid5(project, environment_name)
                asset = uuid5(environment, "server")
                owner = {"customer_id": customer}
                add(inv.projects, project, **owner, name=project_name, slug=f"ledger-{project.hex[:12]}")
                add(inv.environments, environment, **owner, project_id=project,
                    name=environment_name, slug=f"ledger-{environment.hex[:12]}")
                add(inv.assets, asset, **owner, environment_id=environment, name="서버", asset_key="server")
                for name, version in versions.items():
                    component = add(inv.components, uuid5(customer, f"ledger:{name}"), **owner,
                                    name=name, package_key=f"pkg:generic/ledger-{name.lower()}")
                    where = {**owner, "asset_id": asset, "component_id": component, "instance_key": "default"}
                    add(inv.version_evidence, uuid5(asset, name), **where, kind="installed",
                        raw_version=version, source="fixture:ledger", observed_at=now)
                    if name == "JDK" and " 21." in version:
                        add(model.actions, uuid5(asset, ADVISORY), **where, project_id=project,
                            environment_id=environment, advisory=ADVISORY, before_version=version,
                            target_version="Temurin 21.0.13.1+2", assignee="가상 담당자", state="open")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
