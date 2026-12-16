from datetime import datetime
from uuid import uuid4

import pytest
from openpyxl import Workbook

from apps.api.app.advisory_rules import judge, parse, same_version
from apps.api.app.advisories import Range
from apps.api.app.import_workbook import run
from apps.api.tests.test_ledger import anyio_backend, api, collect  # noqa: F401

RANGES = [{"line": "17", "start": "17.0.6", "fixed": "17.0.21.1"}, {"line": "21", "start": None, "fixed": "21.0.13.1"}]


@pytest.mark.parametrize(("version", "expected"), [
    ("Vendor 21.0.10+7", "affected"), ("21.0.13", "affected"), ("21.0.13.1+2", "not_affected"),
    ("21.0.14", "not_affected"), ("17.0.5", "not_affected"), ("17.0.6", "affected"), ("1.8.0_422", "not_affected"),
    ("11.0.2", "not_affected"), ("23.0.1", "unknown"), ("미수집", "unknown"), ("21-ea", "unknown"),
    ("1.8.0_511-perf", "unknown"), ("21.0.10 21.0.13.1", "unknown"), ("2.1.0", "unknown"),
])
def test_judgement(version, expected):
    assert judge([version], RANGES, ["8", "11"])[0] == expected


def test_uncertain_versions_are_never_cleared():
    assert judge(["21.0.13.1", "21.0.10"], RANGES, [])[0] == "unknown"
    assert judge(["21.0.10"], [], [])[0] == "unknown"
    assert judge(["해당 없음"], RANGES, [])[0] == "not_affected"
    assert parse("11.0.0") == parse("11")
    assert same_version("A 21.0.13.1+2", "B C 21.0.13.1+2")
    assert not same_version("21.0.13.1+1", "21.0.13.1+2")
    assert not same_version("미수집", "unknown")


def advisory(code, component):
    return {"code": code, "component": component, "summary": "Synthetic", "ranges": RANGES, "unaffected_lines": ["8"],
            "remediation": "Upgrade", "source": "fixture", "received_on": "2026-12-14"}


@pytest.mark.anyio
async def test_advisory_roles_and_validation(api):  # noqa: F811
    body = advisory(f"CVE-{uuid4().hex}", "JDK")
    assert (await api("POST", "advisories", json=body)).status_code == 403
    for ranges in ([{"line": "21", "fixed": "17.0.1"}], [{"line": "21", "start": "21.0.9", "fixed": "21.0.1"}],
                   [{"line": "21", "fixed": "latest"}]):
        assert (await api("POST", "advisories", "ADMIN", json={**body, "ranges": ranges})).status_code == 422
    created = await api("POST", "advisories", "ADMIN", json=body)
    assert created.status_code == 201, created.text
    assert (await api("POST", "advisories", "ADMIN", json=body)).status_code == 409
    path = f"advisories/{created.json()['id']}/check"
    mine, everyone = (await api("GET", path)).json()["items"], (await api("GET", path, "ADMIN")).json()["items"]
    assert {row["customer"] for row in mine} == {"가상 고객 A"}
    assert {"가상 고객 A", "가상 고객 B"} <= {row["customer"] for row in everyone}
    verdicts = {row["versions"][0]: row["verdict"] for row in everyone}
    assert verdicts["OpenJDK 21.0.6"] == "affected" and verdicts["Corretto 1.8.0_422"] == "not_affected"


@pytest.mark.anyio
async def test_workbook_import(api, tmp_path):  # noqa: F811
    tag, code = uuid4().hex[:6], f"CVE-2026-{uuid4().int % 10**9}"
    when = datetime(2026, 11, 20)
    book = Workbook()
    sheet = book.active
    sheet.title = "서비스 환경"
    sheet.append(["환경 ID", "소속", "제공 형태", "환경", "고객사·서비스", "OS", "JDK 벤더", "JDK\n버전", "Tomcat 버전",
                  "Jenkins\n버전", "DB (종류·버전)", "Scouter 버전", "최종 확인일", "확인 근거", "비고"])

    def environment(number, owner, service, version):
        sheet.append([f"{tag}-{number}", owner, "구축형", "운영", service, "Linux", "Vendor", version,
                      "해당 없음", None, "미수집", "해당 없음", when, "점검", None])
    environment(1, "고객사", f"합성{tag} flow", "21.0.13.1+2")
    environment(2, "고객사", f"합성{tag} flow 젠킨스", "21.0.6")
    environment(3, "본사", f"사내 {tag}", "11.0.2")
    sheet = book.create_sheet("취약점 접수")
    for row in (["구분", "항목", code], ["접수", "별칭", "Synthetic"], [None, "접수일", when],
                [None, "구성요소", "JDK (VM)"], [None, "심각도", "높음"], [None, "취약점 내용", "Synthetic"],
                [None, "영향 버전", "모든 벤더\n- 17: 17.0.6 이상 17.0.21.1 미만\n- 21: 21.0.13.1 미만"],
                [None, "비대상 버전", "Java 8, Java 11, 17.0.5 이하\n예외: Java 8 특수판"], [None, "수정 버전", "21.0.13.1"],
                [None, "임시 완화", None], [None, "출처 (권고문)", "fixture"], [None, "비고", None]):
        sheet.append(row)
    sheet = book.create_sheet("취약점 대응")
    sheet.append(["CVE", "환경 ID", "대상 구분", "고객사·서비스", "환경", "구성요소", "판정 당시 벤더", "판정 당시 버전",
                  "대상\n여부", "부가 조건 (CPU·설정·노출)", "조치 버전", "담당자", "조치 예정일", "상태", "완료일",
                  "출처 (권고문)", "비고"])

    def response(number, version, affected, state):
        sheet.append([code, f"{tag}-{number}", None, None, None, "JDK", "Vendor", version, affected, None,
                      "Vendor 21.0.13.1+2" if affected == "대상" else None, "Fixture", when, state, when, None, None])
    response(1, "21.0.10+7", "대상", "조치 완료")
    response(2, "21.0.6", "대상", "조치 완료")
    response(3, "11.0.2", "비대상", "종결 (비대상)")
    sheet = book.create_sheet("변경 이력")
    sheet.append(["변경일", "환경 ID", "대상 구분", "고객사·서비스", "환경", "구성요소", "변경 전", "변경 후", "사유",
                  "작업자", "검증 결과", "비고"])
    # Same day as the confirmation: the confirmed version must not become a conflict.
    sheet.append([when, f"{tag}-1", None, None, None, "JDK", "21.0.10+7", "21.0.13.1+2", f"{code} 조치", "Fixture", None, None])
    path = tmp_path / "ledger.xlsx"
    book.save(path)

    first = run(path)
    assert [line.split(":")[0] for line in first.review] == [f"{tag}-2"]
    assert run(path).added == {}

    ledger = {row["asset_key"]: row for row in await collect(api, "ledger", "ADMIN")}
    one, two, three = (ledger[f"{tag}-{number}"] for number in (1, 2, 3))
    assert (one["customer"], one["internal"], one["delivery"]) == (f"합성{tag}", False, "구축형")
    assert two["customer"] == one["customer"] and three["internal"] is True
    assert {item["name"]: item["versions"] for item in one["components"]} == {
        "OS": ["Linux"], "JDK": ["Vendor 21.0.13.1+2"], "DB": ["미수집"]}
    actions = {row["asset_key"]: row for row in await collect(api, "actions", "ADMIN") if row["advisory"] == code}
    assert {key[-1]: row["state"] for key, row in actions.items()} == {"1": "done", "2": "verifying", "3": "not_affected"}
    changes = [row for row in await collect(api, "version-changes", "ADMIN") if row["asset_key"] == f"{tag}-1"]
    assert [row["action_id"] for row in changes] == [actions[f"{tag}-1"]["id"]]
    saved = next(row for row in await collect(api, "advisories") if row["code"] == code)
    assert saved["unaffected_lines"] == ["8", "11"] and saved["ranges"] == [{"last": None, **item} for item in RANGES]
    checked = {row["asset_key"]: row["verdict"] for row in (
        await api("GET", f"advisories/{saved['id']}/check", "ADMIN")).json()["items"]}
    assert [checked[f"{tag}-{number}"] for number in (1, 2, 3)] == ["not_affected", "affected", "not_affected"]


def test_an_unknown_fix_never_clears_later_versions():
    ranges = [{"line": "21", "start": None, "last": "21.0.13.0.3", "fixed": None}, {"line": "11.3"}]
    assert judge(["21.0.6"], ranges, [])[0] == "affected"
    assert judge(["Eclipse Temurin 21.0.13.1+2"], ranges, [])[0] == "unknown"
    assert judge(["11.3.2-MariaDB"], ranges, [])[0] == "affected"
    with pytest.raises(ValueError):
        Range(line="21", last="21.0.13", fixed="21.0.14")
