"""Produce one synthetic fixture without reading the host repository."""

import json
import sys
from uuid import UUID


def main():
    raw = sys.stdin.buffer.read(4097)
    if not raw or len(raw) > 4096:
        raise SystemExit("Invalid command size")
    request = json.loads(raw)
    if set(request) != {"approval_id"}:
        raise SystemExit("Unsupported request")
    approval = UUID(request["approval_id"])
    json.dump({"content": f"UniCARE synthetic change\nApproval: {approval}\n"}, sys.stdout)


if __name__ == "__main__":
    main()
