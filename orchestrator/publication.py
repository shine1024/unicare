"""Publish a reviewed patch to an isolated bare Git repository."""

import hashlib
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from unicare_workflow.contracts import ApprovedJob

from .worker import PolicyError, approved_repo, git, output_path, verification_digest


def run_git(repo, *arguments, data=None):
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
         "-c", "protocol.file.allow=always", "-C", str(repo), *arguments],
        env={"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"},
        input=data, capture_output=True, check=True, timeout=15,
    ).stdout


def proof(remote, ref, sha, patch):
    commit = git(remote, "rev-parse", "--verify", ref).decode().strip()
    if git(remote, "rev-parse", f"{commit}^").decode().strip() != sha:
        raise PolicyError("Published branch has a different parent")
    actual = git(remote, "diff", "--no-ext-diff", "--no-textconv", sha, commit)
    if actual != patch:
        raise PolicyError("Published branch carries a different patch")
    artifact = git(remote, "archive", "--format=tar.gz", "--prefix=unicare/", commit)
    return {
        "branch": ref.removeprefix("refs/heads/"), "commit_sha": commit,
        "archive_sha256": hashlib.sha256(artifact).hexdigest(),
    }


def publish(row, repositories, root):
    if row["state"] != "completed":
        raise PolicyError("Work must pass human review before publication")
    job = ApprovedJob.model_validate(row["envelope"])
    repo = approved_repo(job, repositories)
    config = repositories[job.spec.repository_id]
    remote = Path(config["publication_path"]).resolve(strict=True)
    if remote == repo or git(remote, "rev-parse", "--is-bare-repository").strip() != b"true":
        raise PolicyError("Expected an isolated bare Git destination")
    result = row["result"]
    if result["verification"] != "passed":
        raise PolicyError("Work must pass verification")
    patch = result["patch"].encode()
    if hashlib.sha256(patch).hexdigest() != result["patch_sha256"]:
        raise PolicyError("Patch digest changed")
    relative = result["changed_files"]
    if job.spec.python_change:
        policy = config.get("shared_python_files", {}).get(job.spec.python_change.path)
        if not policy or verification_digest(policy) != job.spec.python_change.verification_sha256:
            raise PolicyError("Approved Python verification policy changed")
        total = len(policy["cases"])
        if result.get("test_report") != {"passed": total, "total": total}:
            raise PolicyError("Python change has no passing Docker test report")
    if relative != [output_path(job.spec)]:
        raise PolicyError("Patch changed unauthorized paths")
    ref = f"refs/heads/unicare-review/{row['id'].hex}"
    try:
        return proof(remote, ref, job.spec.base_sha, patch)
    except subprocess.CalledProcessError:
        pass

    with TemporaryDirectory(prefix="publish-", dir=root) as temporary:
        checkout = Path(temporary) / "checkout"
        git(repo, "worktree", "add", "--detach", str(checkout), job.spec.base_sha)
        try:
            run_git(checkout, "apply", "--index", "--check", "-", data=patch)
            run_git(checkout, "apply", "--index", "-", data=patch)
            files = git(checkout, "diff", "--cached", "--name-only", "-z").decode().split("\0")[:-1]
            if files != relative:
                raise PolicyError("Published patch changed unauthorized paths")
            git(checkout, "diff", "--cached", "--check")
            git(checkout, "-c", "user.name=UniCARE Review", "-c", "user.email=review@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-m", "Verified UniCARE maintenance proposal")
            run_git(checkout, "push", str(remote), f"HEAD:{ref}")
            return proof(remote, ref, job.spec.base_sha, patch)
        finally:
            git(repo, "worktree", "remove", "--force", str(checkout))
