"""Create a disposable code-change repository and its local publication policy."""

import argparse
import json
import subprocess
from pathlib import Path


def git(directory, *args):
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-C", str(directory), *args],
        text=True,
    ).strip()


def create(root):
    root.mkdir(parents=True)
    source, target, worktrees = (root / name for name in ("source", "review.git", "worktrees"))
    for directory in (source, target, worktrees):
        directory.mkdir()
    git(source, "init", "-q", "-b", "main")
    (source / "demo").mkdir()
    (source / "demo/percent.py").write_text(
        "def normalize_percent(value):\n    return max(0, value)\n", encoding="utf-8",
    )
    git(source, "add", "demo/percent.py")
    git(source, "-c", "user.name=UniCARE", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", "Synthetic percent normalization fixture")
    git(target, "init", "-q", "--bare")
    config = {
        "maintenance-demo": {
            "synthetic": True,
            "customer_id": "e12f8588-3d60-4178-a6fb-17296906d9d0",
            "project_id": "ecd83749-2bad-4491-99d3-09ffe71dc063",
            "path": str(source),
            "base_sha": git(source, "rev-parse", "HEAD"),
            "publication_path": str(target),
            "allowed_paths": ["demo/"],
            "enabled_providers": ["codex"],
            "shared_python_files": {"demo/percent.py": {"function": "normalize_percent", "cases": [
                {"args": [number], "result": result}
                for number, result in ((-5, 0), (47, 47), (100, 100), (155, 100))
            ]}},
        },
    }
    policy = root / "repositories.json"
    policy.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return policy, worktrees


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="A new empty location for the disposable repositories.")
    options = parser.parse_args()
    policy, worktrees = create(options.directory.resolve())
    print(f"Repository policy file: {policy}")
    print(f"Worktree directory: {worktrees}")
