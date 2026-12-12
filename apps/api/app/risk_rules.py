"""Versioned synthetic feeds. Real feeds need a reviewed refresh policy."""

from dataclasses import dataclass
from datetime import date
import re

from packaging.version import InvalidVersion, Version


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    severity: str
    source: str
    package: str
    lower: str | None = None
    upper: str | None = None
    end: date | None = None
    version: int = 1


RULES = (
    Rule("fixture-osv-1", "cve", "high", "fixture:osv/range-1", "pkg:generic/example-service", "1.0.0", "1.2.1"),
    Rule("fixture-nvd-1", "cve", "medium", "fixture:nvd/range-1", "pkg:pypi/unicare-fixture", "1.0", "2.0"),
    Rule("fixture-eos-1", "eos", "medium", "fixture:vendor/eos-1", "pkg:generic/example-service", end=date(2026, 1, 1)),
    Rule("fixture-compat-1", "compatibility", "medium", "fixture:policy/runtime-1", "pkg:generic/example-service", "1.2.1", "2.0.0"),
)


def version_key(package: str, raw: str):
    if package.startswith("pkg:pypi/"):
        version = Version(raw)
        if version.local is not None:
            raise InvalidVersion(raw)
        return version
    if package.startswith(("pkg:npm/", "pkg:generic/")):
        match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", raw)
        if match:
            return tuple(map(int, match.groups()))
    raise InvalidVersion(raw)


def evaluate(rule: Rule, versions: set[str], today: date):
    if len(versions) != 1:
        return "unknown", "최신 근거가 없거나 서로 상충합니다."
    raw = next(iter(versions))
    try:
        actual = version_key(rule.package, raw)
        if rule.end:
            if today >= rule.end:
                return "affected", f"공급사 지원 종료일은 {rule.end.isoformat()}입니다."
            return "clear", "지원 기간 내입니다."
        inside = version_key(rule.package, rule.lower) <= actual < version_key(rule.package, rule.upper)
    except (InvalidVersion, ValueError):
        return "unknown", "버전 형식 또는 비교 범위를 확인해야 합니다."
    affected = inside if rule.kind == "cve" else not inside
    return (
        "affected" if affected else "clear",
        f"관측 버전 {raw}, 규칙 범위 [{rule.lower}, {rule.upper})",
    )
