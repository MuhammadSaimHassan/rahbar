# The Part B suite + release gate as a Kubernetes Job image (Assignment 3, Part F2).
#   docker build -t rahbar-eval:dev eval
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/tmp

RUN groupadd --gid 10001 rahbar \
    && useradd --uid 10001 --gid rahbar --no-create-home rahbar \
    && pip install --no-cache-dir httpx==0.28.1 pyyaml==6.0.2

WORKDIR /app
COPY --chown=10001:10001 suite.py gate.py compare_runs.py eval_job.py golden.jsonl embedding_pairs.jsonl gate.yaml ./

USER 10001:10001
ENTRYPOINT ["python", "/app/eval_job.py"]
