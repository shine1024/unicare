"""Validate the development handoff without network or third-party modules."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = (
    "STRATEGY REQUIREMENTS ARCHITECTURE TECH_STACK DEVELOPMENT_PLAN DECISIONS "
    "DATA_MODEL API_SPEC SECURITY TEST_PLAN ORCHESTRATOR"
).split()
REQUIRED = [
    "README.md", "AGENTS.md", "CLAUDE.md", "DEVELOPMENT_INSTRUCTIONS.md",
    ".env.example", ".gitignore", "compose.yaml",
    "examples/snapshot-payload.json", "examples/job.json",
    *(f"docs/{name}.md" for name in DOCS),
]


def main():
    for relative in REQUIRED:
        path = ROOT / relative
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Missing or empty: {relative}")
        if path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
        if path.suffix == ".md":
            for target in re.findall(r"\]\(([^ )]+)\)", path.read_text(encoding="utf-8")):
                if ":" in target or target.startswith("#"):
                    continue
                if not (path.parent / target.split("#", 1)[0]).exists():
                    raise SystemExit(f"Broken link in {relative}: {target}")
    if "@AGENTS.md" not in (ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines():
        raise SystemExit("CLAUDE.md must import AGENTS.md")
    print(f"UniCARE package OK ({len(REQUIRED)} required files)")


if __name__ == "__main__":
    main()
