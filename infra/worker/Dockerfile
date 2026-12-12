ARG WORKER_BASE=python:3.13-slim
FROM ${WORKER_BASE}
WORKDIR /work
COPY --chown=65532:65532 worker_container.py /work/worker_container.py
USER 65532:65532
ENTRYPOINT ["python", "-I", "-B", "/work/worker_container.py"]
