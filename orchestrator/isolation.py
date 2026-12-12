import json
import re
import subprocess
from uuid import uuid4

IMAGE = re.compile(r"(?:[a-zA-Z0-9][a-zA-Z0-9._:/-]*@)?sha256:[0-9a-f]{64}")


def worker_args(image, name):
    if not IMAGE.fullmatch(image):
        raise ValueError("Worker image must be pinned by digest or image ID")
    return [
        "docker", "run", "--rm", "--name", name, "--pull=never", "--interactive",
        "--network=none", "--read-only", "--user=65532:65532", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--cpus=1", "--memory=128m",
        "--pids-limit=32", "--log-driver=none", image,
    ]


def docker_request(image, payload):
    name = f"unicare-worker-{uuid4().hex}"
    request = json.dumps(payload, ensure_ascii=False).encode()
    try:
        result = subprocess.run(
            worker_args(image, name), input=request, capture_output=True, check=True, timeout=20,
        )
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=5, check=False)
        raise
    if len(result.stdout) > 4096:
        raise ValueError("Worker output exceeded size limit")
    return json.loads(result.stdout)


def docker_fixture(image, approval_id):
    return docker_request(image, {"approval_id": str(approval_id)})["content"]


def validate_python(image, source, verification):
    return docker_request(image, {"source": source, **verification})
