"""Decide whether a recorded version falls inside an advisory's affected ranges.

Only an exact, understood version can be cleared. Anything else is left for a person.
"""

import re

VERSION = re.compile(r"^(\d+(?:\.\d+)*)(?:_(\d+))?(?:\+\d+)?(?:-MariaDB)?$")


def parse(text):
    """Return the numeric version in text such as 'Eclipse Temurin 21.0.10+7', or None when unclear."""
    found = [match for match in map(VERSION.match, text.split()) if match]
    numeric = [word for word in text.split() if word[0].isdigit()]
    if len(found) != 1 or len(numeric) != 1:
        return None
    parts = [int(part) for part in found[0][1].split(".")]
    if found[0][2]:
        parts.append(int(found[0][2]))
    if parts[0] == 1 and len(parts) > 1 and found[0][2]:
        parts = parts[1:]  # Java 8 and earlier report 1.8.0_422 for 8.0.422.
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def same_version(left, right):
    """Vendor labels vary between records, but a differing build number is a different version."""
    if left == right:
        return True
    builds = {match[1] for match in (re.search(r"\+(\d+)", text) for text in (left, right)) if match}
    return parse(left) is not None and parse(left) == parse(right) and len(builds) < 2


def in_line(version, line):
    prefix = tuple(int(part) for part in line.split("."))
    return (version + (0,) * len(prefix))[:len(prefix)] == prefix


def fixed_for(text, ranges):
    """Return the release that fixes this installation, or None when the notice does not name one."""
    version = parse(text)
    matches = [item for item in ranges if version and in_line(version, item["line"])]
    return matches[0].get("fixed") if len(matches) == 1 else None


NOT_INSTALLED = "해당 없음"  # Recorded where a product is absent, e.g. no DB on a Jenkins server.


def judge(versions, ranges, unaffected_lines):
    if versions == [NOT_INSTALLED]:
        return "not_affected", "설치되어 있지 않습니다."
    if len(versions) != 1:
        return "unknown", "현재 버전 기록이 서로 다릅니다."
    version = parse(versions[0])
    if version is None:
        return "unknown", "버전을 해석할 수 없습니다."
    matches = [item for item in ranges if in_line(version, item["line"])]
    if len(matches) > 1:
        return "unknown", "영향 범위가 겹쳐 있습니다."
    if matches:
        item = matches[0]
        if item.get("start") and version < parse(item["start"]):
            return "not_affected", f"{item['start']} 미만은 영향 없음"
        if item.get("fixed"):
            if version < parse(item["fixed"]):
                return "affected", f"{item['line']} 계열은 {item['fixed']} 미만이 영향"
            return "not_affected", f"수정 버전 {item['fixed']} 이상"
        if item.get("last"):
            if version <= parse(item["last"]):
                return "affected", f"{item['last']}까지 영향, 수정 버전 확인 필요"
            return "unknown", f"{item['last']} 이후 버전의 수정 여부가 확인되지 않았습니다."
        return "affected", f"{item['line']} 계열은 수정 버전이 없습니다."
    for line in unaffected_lines:
        if in_line(version, line):
            return "not_affected", f"{line} 계열은 영향 없음"
    return "unknown", "영향 범위에 없는 계열입니다."
