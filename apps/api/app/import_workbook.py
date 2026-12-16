"""Load a version ledger workbook into the opt-in loopback database.

Usage: python -m apps.api.app.import_workbook <file.xlsx>
Re-running adds new rows but never overwrites what people have since changed in UniCARE.
"""

import os
import re
import sys
from datetime import UTC, date, datetime, time
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert

from . import inventory_model as inv, ledger_model as model
from .advisories import Advisory
from .advisory_rules import same_version
from .config import database_url

ROOT = uuid5(NAMESPACE_URL, "unicare:workbook-ledger")
KST = ZoneInfo("Asia/Seoul")
INTERNAL = "본사"
NOT_PRESENT = {None, "", "해당 없음", "해당없음"}
COMPONENTS = {"OS": "OS", "JDK 버전": "JDK", "Tomcat 버전": "Tomcat", "Jenkins 버전": "Jenkins",
              "DB (종류·버전)": "DB", "Scouter 버전": "Scouter"}
VENDORS = {"JDK": "JDK 벤더"}


def clean(value):
    return value.strip() or None if isinstance(value, str) else value


def rows(sheet):
    lines = sheet.iter_rows(values_only=True)
    header = [re.sub(r"\s+", " ", str(cell or "")).strip() for cell in next(lines)]
    for line in lines:
        row = {name: clean(cell) for name, cell in zip(header, line) if name}
        if any(value is not None for value in row.values()):
            yield row


def day(value, *, end=False):
    """Workbook dates have no time: changes count from the start of the day, confirmations from its end."""
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        value = date.fromisoformat(str(value))
    moment = datetime.combine(value, time(23, 59, 59) if end else time(), KST).astimezone(UTC)
    return min(moment, datetime.now(UTC))


def as_date(value):
    return None if value is None else day(value).astimezone(KST).date()


def text(value):
    return None if value is None else str(value)


def joined(*values):
    return " · ".join(str(value) for value in values if value) or None


class Importer:
    def __init__(self, db):
        self.db = db
        self.assets = {}
        self.added = {}
        self.review = []

    def add(self, table, id, **values):
        saved = self.db.execute(
            insert(table).values(id=id, **values).on_conflict_do_nothing().returning(table.c.id)
        ).first()
        if saved:
            self.added[table.name] = self.added.get(table.name, 0) + 1
        return id

    def evidence(self, where, version, source, observed_at):
        id = uuid5(where["asset_id"], f"{where['component_id']}:{observed_at.isoformat()}:{version}")
        return self.add(inv.version_evidence, id, kind="installed", raw_version=version, source=source[:500],
                        observed_at=observed_at, **{key: where[key] for key in (
                            "customer_id", "asset_id", "component_id", "instance_key")})

    def environment(self, row):
        code, service = row["환경 ID"], row["고객사·서비스"]
        internal = row["소속"] == INTERNAL
        # Customer services are written as "<customer> flow ...", so the customer is the part before it.
        name = INTERNAL if internal else re.split(r"\s+flow\b", service, maxsplit=1)[0].strip()
        customer = uuid5(ROOT, f"customer:{name}")
        self.add(inv.customers, customer, name=name, slug=f"ledger-{customer.hex[:12]}", internal=internal)
        project = uuid5(customer, f"project:{service}")
        delivery = None if row["제공 형태"] in NOT_PRESENT else row["제공 형태"]
        self.add(inv.projects, project, customer_id=customer, name=service,
                 slug=f"ledger-{project.hex[:12]}", delivery=delivery)
        environment = uuid5(project, f"environment:{row['환경']}")
        self.add(inv.environments, environment, customer_id=customer, project_id=project,
                 name=row["환경"], slug=f"ledger-{environment.hex[:12]}")
        asset = uuid5(ROOT, f"asset:{code}")
        self.add(inv.assets, asset, customer_id=customer, environment_id=environment,
                 name=service, asset_key=code, note=row.get("비고"))
        self.assets[code] = {"customer_id": customer, "project_id": project, "environment_id": environment,
                             "asset_id": asset}
        for column, component in COMPONENTS.items():
            if row.get(column) in NOT_PRESENT:
                continue
            version = str(row[column])
            vendor = row.get(VENDORS.get(component, ""))
            if vendor not in NOT_PRESENT:
                version = f"{vendor} {version}"
            self.evidence(self.target(code, component), version, f"관리대장: {row.get('확인 근거') or '근거 미기재'}",
                          day(row["최종 확인일"], end=True))

    def target(self, code, component):
        where = self.assets[code]
        id = uuid5(where["customer_id"], f"component:{component}")
        self.add(inv.components, id, customer_id=where["customer_id"], name=component,
                 package_key=f"pkg:generic/ledger-{component.lower()}")
        return {**where, "component_id": id, "instance_key": "default"}

    def installed(self, where):
        table = inv.version_evidence
        return self.db.execute(select(table.c.raw_version).where(
            table.c.asset_id == where["asset_id"], table.c.component_id == where["component_id"],
            table.c.kind == "installed",
        ).order_by(table.c.observed_at.desc()).limit(1)).scalar_one()

    def advisories(self, sheet):
        lines = list(sheet.iter_rows(values_only=True))
        for column in range(2, len(lines[0])):
            code = clean(lines[0][column])
            if not code:
                continue
            value = {line[1]: text(clean(line[column])) for line in lines[1:] if line[1]}
            received = next(line[column] for line in lines if line[1] == "접수일")
            ranges = [{"line": line, "start": start or None, "fixed": fixed} for line, start, fixed in re.findall(
                r"^-?\s*(\d[\d.]*):\s*(?:([\d.]+) 이상 )?([\d.]+) 미만\s*$", value["영향 버전"] or "", re.M)]
            unaffected = (value["비대상 버전"] or "").split("\n")[0]
            body = Advisory(
                code=code, alias=value["별칭"], component=value["구성요소"].split()[0], severity=value["심각도"],
                summary=value["취약점 내용"], ranges=ranges,
                unaffected_lines=re.findall(r"Java (\d+)(?!\S)", unaffected.replace(",", " ")),
                criteria="\n\n".join(f"[{name}]\n{value[name]}" for name in (
                    "영향 버전", "비대상 버전", "부가 조건", "악용 현황") if value.get(name)),
                remediation=value["수정 버전"], mitigation=value["임시 완화"], source=value["출처 (권고문)"],
                note=value["비고"], received_on=as_date(received),
            )
            self.add(model.advisories, uuid5(ROOT, f"advisory:{code}"), **body.model_dump())

    def action(self, row):
        where = self.target(row["환경 ID"], row["구성요소"])
        vendor = re.sub(r"\s*\(확인 필요\)", "", row["판정 당시 벤더"] or "")
        values = {
            "advisory": row["CVE"], "before_version": f"{vendor} {row['판정 당시 버전']}".strip(),
            "target_version": text(row["조치 버전"]), "assignee": row["담당자"], "due_on": as_date(row["조치 예정일"]),
        }
        note, finished = joined(row["부가 조건 (CPU·설정·노출)"], row["비고"]), row["완료일"]
        current = self.installed(where)
        if row["대상 여부"] == "비대상":
            values |= {"state": "not_affected", "closed_at": day(finished)}
        elif row["대상 여부"] == "대상" and row["상태"] == "조치 완료" and finished:
            values |= {"applied_version": values["target_version"], "worker": row["담당자"], "worked_at": day(finished)}
            if values["target_version"] and same_version(current, values["target_version"]):
                values |= {"state": "done", "closed_at": day(finished)}
            else:
                values["state"] = "verifying"
                note = f"확인 필요: 엑셀은 {as_date(finished)} 조치 완료, 서비스 환경은 {current}"
        else:
            values["state"] = {"조치 중": "in_progress", "보류": "on_hold"}.get(row["상태"], "open")
            if finished:
                note = f"확인 필요: 엑셀 상태는 '{row['상태']}'인데 완료일 {as_date(finished)}이 적혀 있음"
        if note and note.startswith("확인 필요"):
            self.review.append(f"{row['환경 ID']}: {note}")
        id = uuid5(where["asset_id"], f"action:{where['component_id']}:{row['CVE']}")
        self.add(model.actions, id, **where, **values, note=note and note[:500])

    def change(self, row):
        where = self.target(row["환경 ID"], row["구성요소"])
        changed_at, before, after = day(row["변경일"]), str(row["변경 전"]), str(row["변경 후"])
        evidence = self.evidence(where, after, f"관리대장 변경 이력: {row['사유']}", changed_at)
        code = re.search(r"CVE-\d+-\d+", row["사유"] or "")
        action = code and self.db.execute(select(model.actions.c.id).where(
            model.actions.c.id == uuid5(where["asset_id"], f"action:{where['component_id']}:{code[0]}"),
            model.actions.c.state == "done",
        )).scalar_one_or_none()
        self.add(model.version_changes, uuid5(evidence, "change"), **where, evidence_id=evidence, action_id=action,
                 before_version=before, after_version=after, reason=row["사유"] or "사유 미기재",
                 worker=row["작업자"] or "미기재", changed_at=changed_at,
                 verification=(joined(row["검증 결과"], row["비고"]) or "미기재")[:500])


def run(path):
    url = database_url()
    if os.environ.get("UNICARE_LOCAL_AUTH") != "1" or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Workbook import requires opt-in local auth and a loopback database")
    book = load_workbook(path, data_only=True)
    engine = create_engine(url)
    try:
        with engine.begin() as db:
            importer = Importer(db)
            for row in rows(book["서비스 환경"]):
                importer.environment(row)
            importer.advisories(book["취약점 접수"])
            for row in rows(book["취약점 대응"]):
                importer.action(row)
            for row in rows(book["변경 이력"]):
                importer.change(row)
            return importer
    finally:
        engine.dispose()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    result = run(sys.argv[1])
    print("추가:", result.added)
    print("\n".join(["확인 필요:", *result.review]) if result.review else "확인 필요 없음")
