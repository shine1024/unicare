"""Open a draft PR only for a reviewed commit already visible on GitHub."""

import re

import httpx

REPOSITORY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9_.-]+")


class ReviewUnavailable(RuntimeError):
    pass


def open_draft(client, repository, publication):
    if not REPOSITORY.fullmatch(repository):
        raise ReviewUnavailable("Invalid repository policy")
    branch = publication["branch"]
    if not re.fullmatch(r"unicare-review/[0-9a-f]{32}", branch):
        raise ReviewUnavailable("Invalid review branch")
    expected = publication["commit_sha"]
    slug = f"/repos/{repository}"
    actual = client.get(f"{slug}/git/ref/heads/{branch}")
    if actual.status_code != 200 or actual.json().get("object", {}).get("sha") != expected:
        raise ReviewUnavailable("Reviewed commit is not available on the configured GitHub branch")
    owner = repository.split("/", 1)[0]
    existing = client.get(f"{slug}/pulls", params={"head": f"{owner}:{branch}", "base": "main", "state": "open"})
    existing.raise_for_status()
    for pull in existing.json():
        if pull.get("head", {}).get("sha") == expected:
            return {"number": pull["number"], "url": pull["html_url"]}
    proposed = client.post(f"{slug}/pulls", json={
        "title": "UniCARE maintenance proposal", "head": branch, "base": "main", "draft": True,
        "body": f"Verified commit: `{expected}`\nRelease archive SHA-256: `{publication['archive_sha256']}`",
    })
    proposed.raise_for_status()
    pull = proposed.json()
    return {"number": pull["number"], "url": pull["html_url"]}
