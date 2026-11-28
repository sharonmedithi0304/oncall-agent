# Stage 1: Build React dashboard
FROM node:20-alpine AS frontend
WORKDIR /dashboard
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

# Stage 2: Python runtime for demo_app + agent API
FROM python:3.11-slim AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd -r appuser && useradd -r -g appuser -m -d /app appuser

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend /dashboard/dist /app/dashboard/dist

RUN mkdir -p /app/data /app/audit /app/incident_reports \
    && chown -R appuser:appuser /app

USER appuser

RUN git config --global user.name "OnCall AI" \
    && git config --global user.email "oncall-ai@example.com" \
    && git config --global --add safe.directory /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8001 \
    DATA_DIR=/app/data

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8001\")}/api/health', timeout=3)" || exit 1

CMD ["python", "start.py"]
