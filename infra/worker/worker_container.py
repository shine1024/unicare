"""Validate supplied synthetic work without mounting the host repository."""

import ast
import json
import sys
from uuid import UUID

MAX_INPUT = 16_384
BUILTINS = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict, "enumerate": enumerate,
    "float": float, "int": int, "len": len, "list": list, "max": max, "min": min,
    "range": range, "round": round, "set": set, "sorted": sorted, "str": str, "sum": sum,
    "tuple": tuple, "ValueError": ValueError, "TypeError": TypeError,
}


def evaluate(request):
    try:
        tree = ast.parse(request["source"], filename="candidate.py")
        if any(isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef)) or
               (isinstance(node, ast.Attribute) and node.attr.startswith("_")) or
               (isinstance(node, ast.Name) and node.id.startswith("__")) for node in ast.walk(tree)):
            return {"passed": 0, "total": len(request["cases"]), "error": "disallowed_syntax"}
        namespace = {"__builtins__": BUILTINS}
        exec(compile(tree, "candidate.py", "exec"), namespace)
        function = namespace[request["function"]]
        passed = sum(function(*case["args"]) == case["result"] for case in request["cases"])
        return {"passed": passed, "total": len(request["cases"])}
    except Exception:
        return {"passed": 0, "total": len(request["cases"]), "error": "candidate_exception"}


def main():
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if not raw or len(raw) > MAX_INPUT:
        raise SystemExit("Invalid command size")
    request = json.loads(raw)
    if set(request) == {"source", "function", "cases"}:
        json.dump(evaluate(request), sys.stdout)
    elif set(request) == {"approval_id"}:
        approval = UUID(request["approval_id"])
        json.dump({"content": f"UniCARE synthetic change\nApproval: {approval}\n"}, sys.stdout)
    else:
        raise SystemExit("Unsupported request")


if __name__ == "__main__":
    main()
