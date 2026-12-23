# Pre-hardening DataOps Dockerfile
# NOTE (SecOps handoff): intentionally NOT production-hardened.
#   - Base image pinned by tag, not digest
#   - Runs as root
#   - Single-stage build
#   - No HEALTHCHECK / resource limits (see docker-compose.yml)
# Track remediation in SECURITY_HANDOFF.md (SEC-07).
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Medallion + log directories (also created at runtime by settings.ensure_directories)
RUN mkdir -p data/incoming data/bronze data/silver data/gold logs

EXPOSE 8000

# First boot: seed synthetic data, run the pipeline, then serve the dashboard.
# Restarts re-run the pipeline over the persisted ./data volume.
CMD ["sh", "-c", "python -m src.orchestration.cli generate --orders 600 --events 1800 && python -m src.orchestration.cli run && uvicorn src.api.app:app --host 0.0.0.0 --port 8000"]
