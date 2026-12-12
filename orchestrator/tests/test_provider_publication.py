from pathlib import Path

import httpx
import pytest

from orchestrator.github_review import ReviewUnavailable, open_draft
from orchestrator.provider_runner import command
from unicare_workflow.contracts import WorkSpec, subject_hash

SCOPE = "12345678-1234-1234-1234-123456789abc"


def test_approval_binds_provider_and_no_shell():
    spec = WorkSpec(
        customer_id=SCOPE, project_id=SCOPE, repository_id="hq-synthetic", base_sha="a" * 40,
        allowed_paths=["docs/"], validation_profile="maintenance_note", provider="codex",
    )
    assert subject_hash(spec) != subject_hash(spec.model_copy(update={"provider": "claude"}))
    codex = command("codex", Path("/tmp/example"))
    claude = command("claude", Path("/tmp/example"))
    assert codex[codex.index("--disable") + 1] == "shell_tool"
    assert codex[codex.index("--sandbox") + 1] == "read-only"
    assert claude[claude.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in claude


def test_draft_pr_requires_exact_sha_and_reuses_existing():
    requests = []
    matched = False
    created = False
    branch = "unicare-review/" + "a" * 32
    sha = "b" * 40
    pull = {"number": 1, "html_url": "https://github.com/example/unicare/pull/1", "head": {"sha": sha}}

    def response(request):
        nonlocal created
        requests.append(request)
        if "/git/ref/heads/" in request.url.path:
            return httpx.Response(200, json={"object": {"sha": sha if matched else "c" * 40}})
        if request.method == "GET":
            return httpx.Response(200, json=[pull] if created else [])
        created = True
        assert b'"draft":true' in request.content
        return httpx.Response(201, json=pull)

    publication = {"branch": branch, "commit_sha": sha, "archive_sha256": "d" * 64}
    with httpx.Client(base_url="https://api.github.com", transport=httpx.MockTransport(response)) as client:
        with pytest.raises(ReviewUnavailable):
            open_draft(client, "example/unicare", publication)
        assert len(requests) == 1
        matched = True
        assert open_draft(client, "example/unicare", publication)["number"] == 1
        assert open_draft(client, "example/unicare", publication)["number"] == 1
    assert sum(request.method == "POST" for request in requests) == 1
