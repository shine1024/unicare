"""Process approved synthetic jobs without running repository-supplied commands."""

import hashlib
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from unicare_workflow.contracts import ApprovedJob

from .db import engine
from .isolation import docker_fixture, validate_python
from .provider_runner import ProviderUnavailable, draft, revise_python
from .state import Conflict, claim, worker_step


class PolicyError(RuntimeError):
    pass


def git(repo, *arguments):
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never",
         "-c", "core.fsmonitor=false",
         "-C", str(repo), *arguments],
        env={"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"},
        capture_output=True, check=True, timeout=12,
    )
    return result.stdout


def approved_repo(job, repositories):
    config = repositories.get(job.spec.repository_id)
    if not config or not config.get("synthetic") or set(job.spec.allowed_paths) - set(config["allowed_paths"]):
        raise PolicyError("Repository or path not allowed")
    repo = Path(config["path"]).resolve(strict=True)
    if git(repo, "rev-parse", "--show-toplevel").decode().strip() != str(repo):
        raise PolicyError("Repository root mismatch")
    if git(repo, "rev-parse", "--verify", f"{job.spec.base_sha}^{{commit}}").decode().strip() != job.spec.base_sha:
        raise PolicyError("Base ref did not resolve to approved commit")
    return repo


def output_path(spec):
    if spec.python_change is not None:
        return spec.python_change.path
    filename = "unicare-maintenance-note.txt" if spec.provider else "unicare-orchestrator-fixture.txt"
    return f"{spec.allowed_paths[0]}{filename}"


def verification_digest(cases):
    canonical = json.dumps(cases, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def generate_python(target, spec, policy):
    change = spec.python_change
    verification = policy.get("shared_python_files", {}).get(change.path)
    if not verification or verification_digest(verification) != change.verification_sha256:
        raise PolicyError("Approved Python verification policy changed")
    cases = verification["cases"]
    if not 2 <= len(cases) <= 30 or set(verification) != {"function", "cases"}:
        raise PolicyError("Invalid Python verification policy")
    if not target.is_file() or target.stat().st_size > 8000:
        raise PolicyError("Approved Python source file is missing or too large")
    before = target.read_text(encoding="utf-8")
    content = revise_python(spec.provider, change.task, before)
    if before == content:
        raise PolicyError("No source change was proposed")
    target.write_text(content, encoding="utf-8")
    return content, verification


def synthetic_patch(job, repositories, root, enter_verification):
    repo = approved_repo(job, repositories)
    with TemporaryDirectory(prefix="job-", dir=root) as temporary:
        checkout = Path(temporary) / "checkout"
        git(repo, "worktree", "add", "--detach", str(checkout), job.spec.base_sha)
        try:
            provider = job.spec.provider
            config = repositories[job.spec.repository_id]
            image = os.environ.get("UNICARE_WORKER_IMAGE")
            if job.spec.validation_profile in {"maintenance_note", "python_change"}:
                if provider not in config.get("enabled_providers", []) or not image:
                    raise PolicyError("Provider or Docker validation policy not enabled")
            elif provider is not None:
                raise PolicyError("The fixture profile does not use a provider")
            relative = output_path(job.spec)
            target = checkout / relative
            if not target.resolve().is_relative_to(checkout) or target.is_symlink() or any(
                parent.is_symlink() for parent in target.parents if parent.is_relative_to(checkout)
            ):
                raise PolicyError("Unsafe worktree path")
            report = None
            if job.spec.python_change:
                content, verification = generate_python(target, job.spec, config)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                expected = f"UniCARE synthetic change\nApproval: {job.approval_id}\n"
                content = docker_fixture(image, job.approval_id) if image else expected
                if content != expected:
                    raise PolicyError("Unexpected worker output")
                if provider:
                    content = draft(provider)
                try:
                    with target.open("x", encoding="utf-8") as stream:
                        stream.write(content)
                except FileExistsError as exc:
                    raise PolicyError("Worker output path already exists") from exc
                git(checkout, "add", "-N", "--", relative)
            if not enter_verification():
                return None
            if job.spec.python_change:
                report = validate_python(image, content, verification)
                if report != {"passed": len(verification["cases"]), "total": len(verification["cases"])}:
                    raise PolicyError("Candidate did not pass the approved Docker tests")
            files = git(checkout, "diff", "--name-only", "-z").decode().split("\0")
            if files != [relative, ""] or git(checkout, "ls-files", "--others", "--exclude-standard", "-z"):
                raise PolicyError("Unexpected modified paths")
            git(checkout, "diff", "--check", "--", relative)
            patch = git(checkout, "diff", "--no-ext-diff", "--no-textconv", "--", relative)
            if not patch or len(patch) > 16_384:
                raise PolicyError("Invalid patch size")
            return {
                "adapter": provider or ("docker-fake" if image else "fake"), "changed_files": [relative], "patch": patch.decode(),
                "patch_sha256": hashlib.sha256(patch).hexdigest(), "verification": "passed",
                **({"test_report": report} if report is not None else {}),
            }
        finally:
            git(repo, "worktree", "remove", "--force", str(checkout))


def run_one(db, repositories, root, job_id=None):
    with db.begin() as connection:
        row = claim(connection, job_id)
    if row is None:
        return None
    id, lease = row["id"], row["lease"]

    def step(state, **values):
        with db.begin() as connection:
            return worker_step(connection, id, lease, state, **values)["state"]

    try:
        if step("running") != "running":
            return id
        job = ApprovedJob.model_validate(row["envelope"])
        result = synthetic_patch(job, repositories, root, lambda: step("verifying") == "verifying")
        if result is not None:
            step("awaiting_review", result=result)
    except (PolicyError, FileNotFoundError, ValueError, KeyError):
        step("failed", error="policy_rejected")
    except (ProviderUnavailable, subprocess.SubprocessError, OSError):
        step("retry_wait", error="worker_unavailable")
    except Conflict:
        # A cancelled or expired lease cannot publish a result.
        pass
    return id


def main():
    root = Path(os.environ["UNICARE_ORCHESTRATOR_WORKDIR"]).resolve(strict=True)
    repositories = json.loads(Path(os.environ["UNICARE_ORCHESTRATOR_REPOSITORIES"]).read_text(encoding="utf-8"))
    db = engine()
    try:
        run_one(db, repositories, root)
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
