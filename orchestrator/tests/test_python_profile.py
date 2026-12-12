import json
from pathlib import Path
from subprocess import run
from sys import executable
from uuid import uuid4

import pytest
from pydantic import ValidationError

from orchestrator.worker import verification_digest
from unicare_workflow.contracts import WorkSpec, subject_hash

CASES = {"function": "clamp", "cases": [{"args": [-1], "result": 0}, {"args": [110], "result": 100}]}


def test_code_scope_and_expected_cases_are_bound_to_approval():
    change = {"path": "demo/clamp.py", "task": "Clamp at both limits", "verification_sha256": verification_digest(CASES)}
    values = dict(project_id=uuid4(), customer_id=uuid4(), repository_id="fixture", base_sha="a" * 40,
                  allowed_paths=["demo/"], provider="codex", validation_profile="python_change")
    first = WorkSpec(**values, python_change=change)
    second = WorkSpec(**values, python_change={**change, "task": "Change only the upper limit"})
    assert subject_hash(first) != subject_hash(second)
    with pytest.raises(ValidationError):
        WorkSpec(**values, python_change={**change, "path": "outside/clamp.py"})
    with pytest.raises(ValidationError):
        WorkSpec(**values, python_change={**change, "path": "demo/../clamp.py"})


@pytest.mark.parametrize(("source", "report"), [
    ("def clamp(value):\n    return max(0, min(value, 100))\n", {"passed": 2, "total": 2}),
    ("def clamp(value):\n    return max(0, value)\n", {"passed": 1, "total": 2}),
    ("import os\ndef clamp(value):\n    return value\n",
     {"passed": 0, "total": 2, "error": "disallowed_syntax"}),
])
def test_validation_result(source, report):
    worker = Path("infra/worker/worker_container.py")
    result = run([executable, "-I", "-B", str(worker)], input=json.dumps({"source": source, **CASES}),
                 text=True, capture_output=True, check=True)
    assert json.loads(result.stdout) == report
