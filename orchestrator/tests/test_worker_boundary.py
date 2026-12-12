from pathlib import Path
from subprocess import run
from sys import executable
from uuid import uuid4

import pytest

from orchestrator.isolation import worker_args
from orchestrator.provider_contracts import claude_json, codex_jsonl

FIXTURES = Path(__file__).parent / "fixtures"


def test_approved_worker_command_and_protocol():
    spec = worker_args("sha256:" + "a" * 64, "unicare-fixture")
    assert "--network=none" in spec
    assert "--read-only" in spec
    assert "--cap-drop=ALL" in spec
    assert "--security-opt=no-new-privileges" in spec
    assert not {"--privileged", "-v", "--volume", "--mount", "--env-file"} & set(spec)
    with pytest.raises(ValueError):
        worker_args("python:latest", "unicare-fixture")
    target = Path("infra/worker/worker_container.py")
    request = '{"approval_id":"%s"}' % uuid4()
    result = run([executable, "-I", "-B", str(target)], input=request, text=True, capture_output=True, check=True)
    assert "UniCARE synthetic change" in result.stdout


def test_cli_fixture_contracts():
    codex = codex_jsonl((FIXTURES / "codex.jsonl").read_text())
    claude = claude_json((FIXTURES / "claude.json").read_text())
    assert codex.state == claude.state == "completed"
    assert codex.summary == claude.summary
    assert codex_jsonl('{"type":"item.started"}').state == "incomplete"
    assert claude_json('{"type":"result","subtype":"error","is_error":true}').state == "failed"
