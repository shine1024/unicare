"""Bounded AI drafting in an empty directory, isolated from the repository."""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .provider_contracts import claude_json, codex_jsonl

PROMPT = (
    "Draft a short Korean maintenance note for a synthetic local status endpoint. "
    "Explain how to interpret readiness and request a manual review when availability changes. "
    "Use plain text, no code, URLs, credentials, tool calls, or reference to external systems."
)


class ProviderUnavailable(RuntimeError):
    pass


def command(provider, directory):
    if provider == "codex":
        return [
            "codex", "--disable", "shell_tool", "--ask-for-approval", "never",
            "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral",
            "--ignore-user-config", "--json", "-C", str(directory), PROMPT,
        ]
    if provider == "claude":
        return [
            "claude", "--print", "--output-format", "json", "--tools", "",
            "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--no-session-persistence", PROMPT,
        ]
    raise ValueError("Unsupported provider")


def draft(provider):
    if shutil.which(provider) is None:
        raise ProviderUnavailable("Provider CLI not installed")
    with TemporaryDirectory(prefix="unicare-provider-") as directory:
        try:
            environment = {name: os.environ[name] for name in (
                "PATH", "HOME", "USER", "LANG", "LC_ALL", "SSL_CERT_FILE",
                "OPENAI_API_KEY" if provider == "codex" else "ANTHROPIC_API_KEY",
            ) if name in os.environ}
            process = subprocess.run(
                command(provider, Path(directory)), cwd=directory, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                timeout=55, check=True, env=environment,
            )
            if len(process.stdout) > 1_000_000:
                raise ProviderUnavailable("Provider output is too large")
            result = (codex_jsonl if provider == "codex" else claude_json)(process.stdout)
        except (subprocess.SubprocessError, OSError, ValueError, TypeError) as exc:
            raise ProviderUnavailable("Provider request did not complete") from exc
    if result.state != "completed":
        raise ProviderUnavailable("Provider did not complete the draft")
    note = result.summary.strip()
    if not 20 <= len(note) <= 1000 or any(
        not character.isprintable() and character not in "\n\t" for character in note
    ):
        raise ProviderUnavailable("Provider returned invalid text")
    if any(item in note.casefold() for item in ("http://", "https://", "```", "-----begin")):
        raise ProviderUnavailable("Provider returned content outside the drafting profile")
    return note + "\n"
