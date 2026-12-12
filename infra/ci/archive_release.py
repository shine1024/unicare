"""Produce a deterministic archive and bind the Git commit to its digest."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def main():
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    with (output / "unicare-source.tar.gz").open("wb") as archive:
        subprocess.run(["git", "archive", "--format=tar.gz", "--prefix=unicare/", commit], stdout=archive, check=True)
    with (output / "unicare-source.tar.gz").open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    (output / "release.json").write_text(json.dumps(
        {"commit_sha": commit, "digest": digest}, sort_keys=True,
    ) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
