# OnCall AI: Autonomous On-Call Engineer

[![Live Demo](https://img.shields.io/badge/Live%20Demo-oncall--agent--1.onrender.com-06b6d4?style=flat-square)](https://oncall-agent-1.onrender.com)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?style=flat-square)](agent/api.py)
[![React](https://img.shields.io/badge/React-Dashboard-61DAFB?style=flat-square)](dashboard/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=flat-square)](Dockerfile)

OnCall AI is an autonomous incident-response and self-healing SRE agent that watches a live checkout service, ingests multi-source alerts (Datadog, Sentry, Prometheus, CloudWatch, OTLP), diagnoses root causes using Gemini or offline heuristics plus Olostep web research and past-incident memory, gates changes through a risk-tiered policy engine and human approval (Dashboard, Telegram, or propose-only MCP), verifies recovery under live traffic bursts with automatic rollback, and records every step in a SHA-256 hash-chained audit trail.

## Try It Live

- **Live demo**: https://oncall-agent-1.onrender.com *(Kept awake by an uptime monitor. If the first load is slow, wait up to a minute.)*
- **Judge walkthrough**:
  1. Pick **Pool Exhaustion** and click **Break checkout**.
  2. Wait for the diagnosis, then click **Approve** in the **Approval Gate**.
  3. Watch the timeline turn green and the **RECOVERED** card appear, then open the **Benchmark** tab.
- **Demo memory**: The live demo runs in `DEMO_MODE` with seeded history (`seed/memory_seed.json`). The **Untrained** button is in the top bar and clears memory so judges can watch it learn (click **Trained** to reload the seeded history).

## Honest Scope

The target application is a simulated FastAPI checkout service (`demo_app/`) with 9 injected fault types (6 in the published benchmark, 3 added after review) and 3 real code bugs (`demo_app/checkout_logic.py`); the detection, diagnosis, policy gating, approval workflow, traffic-burst verification, automatic rollback, and SHA-256 hash-chained audit mechanisms are real.

## Quick Start in 3 Commands (Docker)

```bash
cp .env.example .env        # optional: add GEMINI_API_KEY, OLOSTEP_API_KEY, TELEGRAM_BOT_TOKEN, etc.
docker compose up --build   # builds React dashboard + starts demo_app (:8000) & agent API (:8001)
# Open http://localhost:8001
```

Single-port production mode serves the built React dashboard at `/` and all API endpoints under `/api` on port `8001` (`$PORT`).

## Results

Measured by the controlled A/B benchmark ([`benchmark/run.py`](benchmark/run.py), **3 rounds** x 6 fault types = 18 incidents per arm per seed across **5 seeds (`1–5`)** = 90 incidents per arm total, stored in [`benchmark/results.json`](benchmark/results.json)). Both arms use the **same offline heuristic reasoning**, **memory is the only difference**, and all recovery times are **simulated seconds on the demo service**:

| Metric | Memory OFF (Mean, Min–Max) | Memory ON (Mean, Min–Max) | Delta (Mean) |
|---|---|---|---|
| **First-try success rate** | **30.0%** (`16.7%–33.3%`) | **76.7%** (`72.2%–77.8%`, 100% in Rounds 2–3) | **+46.7 pts** |
| **Average wrong attempts** | **1.07** (`0.83–1.33`) | **0.35** (`0.28–0.44`) | **-67%** |
| **Average time to fix** | **2.19s** (`2.05s–2.32s`) | **1.48s** (`1.44s–1.54s`) | **-32%** |

> Headline from `benchmark/results.json`: *"Memory cut wrong attempts by 67% and time-to-fix by 32% (mean across 5 seeds)"*.

## Key Features

- **Single-Port Production Server**: [`start.py`](start.py) runs internal `demo_app` (`:8000`) and public `agent.api` (`:$PORT`, default `8001`) serving `dashboard/dist` at `/` with SPA fallback and `/api/health`.
- **6 Infrastructure Faults + Real Source Code Patching**: Diagnoses & remediates runtime faults (`pool_exhaustion`, `slow_query`, `bad_deploy`, `memory_leak`, `downstream_timeout`, `cache_disabled`) and source-code tracebacks (`demo_app/checkout_logic.py`) verified inside an isolated `pytest` sandbox.
- **Policy-Gated, Backend-Enforced Approvals & Safety Validator**: Risk tiers (`policies.yaml`), single-use time-bounded `approval_id` tokens enforced on `/api/fix` and `/api/codefix/approve` (and shared with Telegram + `policy:auto`), a deterministic safety validator (`agent/validator.py`) between diagnosis and remediation (treating Olostep snippets as untrusted), sustained two-burst recovery verification with automatic rollback on regression, and propose-only MCP server (`agent/mcp_server.py`).
- **Tamper-Evident Audit & Citations**: SHA-256 hash-chained `audit.log` (`/api/audit/verify` and non-destructive `/api/audit/tamper-test`), normalized Olostep troubleshooting citations (`agent/research.py`), 10-section GitHub PR bodies (`agent/pr_body.py`), and Markdown incident reports.
- **Public Demo Safety (`DEMO_MODE=true`) & Optional `API_TOKEN`**: Blocks remote git pushes/PRs, enforces 30 write-requests/min per-IP rate limiting on `/api`, rejects webhook ingest without a non-default `WEBHOOK_SECRET`, auto-resets demo data every 30 minutes, and shows a **Demo mode** badge in the sidebar. When `API_TOKEN` is unset (including demo mode), the dashboard works with no login; when `API_TOKEN` is set in the environment, all mutating write endpoints (`/api/fix`, `/api/reset`, `/api/memory`, `/api/admin/*`, `/api/codefix/*`, etc.) require `Authorization: Bearer <token>`.

## Documentation

- [Architecture & Safety Design](docs/ARCHITECTURE.md) — End-to-end Mermaid pipeline and safety guarantees.
- [Deployment Guide](docs/DEPLOY.md) — Step-by-step instructions for Render (`render.yaml`) and Docker on any VPS.
- [MCP Server Guide](docs/mcp.md) — Connecting Claude Desktop / Antigravity over `stdio` (propose-only).

## Judging Criteria Map

| Criteria | What It Demonstrates | Where in the Repo |
|---|---|---|
| **Live on real problem** | Fault injection + live FastAPI checkout service, OTLP/webhook ingestion, real `checkout_logic.py` traceback patching & hot-reload, single-port Docker/Render deployment | [`demo_app/main.py`](demo_app/main.py), [`agent/codefix.py`](agent/codefix.py), [`start.py`](start.py), [`Dockerfile`](Dockerfile), [`render.yaml`](render.yaml) |
| **Evidence** | Controlled 18-incident A/B benchmark (`results.json`, `results.csv`), live p95/error verification bursts, sandbox `pytest` before/after output, SHA-256 hash-chained audit log | [`benchmark/results.json`](benchmark/results.json), [`agent/audit.py`](agent/audit.py), [`tests/`](tests/) |
| **Ambition** | Full autonomous loop: multi-source ingest -> Olostep research + memory recall -> Gemini/offline diagnosis -> policy engine -> Telegram/Dashboard/MCP -> sandbox patch -> PR & incident report | [`agent/api.py`](agent/api.py), [`agent/research.py`](agent/research.py), [`agent/telegram_bot.py`](agent/telegram_bot.py), [`agent/mcp_server.py`](agent/mcp_server.py) |
| **Company potential** | Multi-service registry (`services.yaml`), configurable risk tiers (`policies.yaml`), signed n8n webhooks, Datadog/Sentry/Prometheus/CloudWatch adapters, public `DEMO_MODE` safety guards | [`services.yaml`](services.yaml), [`policies.yaml`](policies.yaml), [`agent/ingest.py`](agent/ingest.py), [`agent/n8n.py`](agent/n8n.py) |

## Supported Faults & Remediation

| Fault | Symptom | Right Fix | Plausible Wrong Fix | Description |
|---|---|---|---|---|
| `pool_exhaustion` | 503 errors (`QueuePool limit reached`), high p95 | `rollback_config` | `scale_pool` | DB connections held too long (2s) |
| `slow_query` | Elevated p95 latency (0.8-1.5s), 0 errors | `add_index` | `restart_service`, `scale_pool` | Missing database index causes table scan |
| `bad_deploy` | ~40% 500 errors (`NullReference in apply_discount`), v3.8.3 | `rollback_deploy` | `restart_service` | Buggy release deployed, flips version to v3.8.3 |
| `memory_leak` | Latency creeps up, log `memory 85% of limit` | `restart_service` | `scale_pool` | Heap buffer grows on each request |
| `downstream_timeout` | 504 errors (`payment-gateway timeout`), 3s delay | `enable_circuit_breaker` | `restart_service` | Downstream payment provider hangs |
| `cache_disabled` | High p95 latency (0.6-0.8s), 0 errors | `enable_cache` | `scale_pool` | Cache layer disabled, all requests hit DB |
| `disk_full` | 507 errors (`no space left on device`) | `free_disk_space` | `restart_service` | Disk exhausted by logs/temp files |
| `cert_expired` | 502 errors (`TLS certificate expired`) | `rotate_certificate` | `restart_service` | Downstream TLS handshake fails |
| `rate_limited` | 429 errors (`rate limit exceeded`) | `enable_request_backoff` | `restart_service` | Upstream API throttles the service |

## Security Hardening (post-review)

- **Approval is bound to the exact fix**: a SHA-256 of the diff/file is stored with the single-use `approval_id`; swapping the fix after approval is rejected (403) and burns the approval. `/api/codefix/approve` only applies the server-held proposal, never a caller-supplied one.
- **No AI code runs before approval, and never unscreened**: diffs are scanned for dangerous constructs (os/subprocess/socket imports, eval/exec/open, dunders) before any sandbox test; tests run in a subprocess with a scrubbed environment (no API keys) and CPU/memory/file-size limits.
- Honest caveat: this is defense in depth, not a true sandbox. Production should run patch tests in a network-less container (gVisor/Firecracker).
- **Memory decay**: learned memories have a 30-day half-life, and are ignored when stale or learned in a different context (service/version/config). Tests: `tests/test_security_hardening.py`, `tests/test_memory_decay.py`, `tests/test_new_faults.py`.

## Real Code Fix Pipeline

The agent can diagnose and fix real software bugs in application source code (`demo_app/checkout_logic.py`):
- **Traceback Ingestion**: Unhandled exceptions log full JSON stack traces (file, line number, exception class, frames) to `app.log`.
- **Patch Generation**: Unified diff generated via Gemini LLM (with model fallback) or deterministic offline patcher (`offline-patcher`).
- **Safety Whitelist**: Strict path validation prevents diffs from modifying any file outside `demo_app/`.
- **Sandbox Pre-Verification**: Copies code and tests to an isolated temporary sandbox, executes `pytest tests/test_checkout_logic.py`, and confirms tests fail before the patch and pass after the patch.
- **Human Approval & Hot Reload**: Patches are applied to the real workspace only upon operator approval, followed by module hot-reloading and verification traffic bursts.
- **Git & GitHub PR**: Automatically creates branch `fix/<incident-id>`, commits the patch locally, and opens a GitHub PR if `GITHUB_TOKEN` is present (or outputs compare URL / PR body).
- **Incident Markdown Reports**: Writes comprehensive reports to `incident_reports/<incident-id>.md` documenting the timeline, root cause, diff, sandbox tests, and recovery metrics.
- **Code Fix Memory**: Remembers past code fixes by `(exception, file)` signature to instantly reuse verified patches on recurring regressions.

## System Architecture

```mermaid
flowchart TD
    subgraph Ingestion["1. Alert & Telemetry Ingestion"]
        DD["Datadog Webhook"] --> IngestAPI["/api/ingest/{source}"]
        Sentry["Sentry Issue Alert"] --> IngestAPI
        Prom["Prometheus Alertmanager"] --> IngestAPI
        CW["AWS CloudWatch via SNS"] --> IngestAPI
        Generic["Generic Webhooks"] --> IngestAPI
        OTLP["OTLP Logs Receiver"] --> LogAPI["/v1/logs"]
        LocalLogs["Local app.log"] --> Collector
        LogAPI --> IngestedStore[("audit/ingested_logs.jsonl")]
        IngestedStore --> Collector["Log Collector (agent/collect.py)"]
    end

    subgraph Normalization["2. Normalization & Registry"]
        IngestAPI -->|X-Webhook-Secret| Adapters["Adapters (agent/ingest.py)"]
        Adapters --> IncidentModel["Unified Incident Model"]
        ServicesYAML[("services.yaml Registry")] --> IncidentModel
    end

    subgraph Reasoning["3. Reasoning & Policy Engine"]
        IncidentModel --> Diagnose["Diagnosis (agent/diagnose.py)"]
        Collector --> Diagnose
        Diagnose --> FixProposal["Proposed Fix & Evidence"]
        FixProposal --> PolicyEngine["Policy Engine (agent/policy.py)"]
        PoliciesYAML[("policies.yaml")] --> PolicyEngine
        PolicyEngine -->|Decision| DecisionCheck{"AUTO_APPLY | NEEDS_APPROVAL | BLOCKED"}
    end

    subgraph Remediation["4. Safe Remediation & Rollback"]
        DecisionCheck -->|AUTO_APPLY or Approved| Snapshot["State / Source Snapshot"]
        Snapshot --> Execution["Apply Action / Patch (agent/core.py)"]
        Execution --> Verification["Traffic Verification Burst"]
        Verification --> RecCheck{"Recovered & SLO Met?"}
        RecCheck -->|Yes| Resolved["Mark Recovered & Store Memory"]
        RecCheck -->|No| AutoRollback["Automatic Rollback to Snapshot"]
    end

    subgraph Audit["5. Tamper-Evident Audit Trail"]
        IncidentModel -.-> AuditLog
        PolicyEngine -.-> AuditLog
        Execution -.-> AuditLog
        Verification -.-> AuditLog
        AutoRollback -.-> AuditLog
        AuditLog[("audit/audit.log (SHA-256 Hash Chain)")] --> AuditVerify["/api/audit/verify"]
    end

    subgraph UI["6. Glassmorphism Dashboard"]
        AuditVerify --> Dashboard["React Dashboard (Port 5173)"]
        IncidentModel --> Dashboard
        PolicyEngine --> Dashboard
        Dashboard -->|Manual Rollback| RollbackAPI["/api/rollback"]
    end
```

## Integrations

- **Alert Webhook Ingestion (`POST /api/ingest/{source}`)**: Standardized adapters normalize webhooks from **Datadog**, **Sentry**, **Prometheus Alertmanager**, **AWS CloudWatch (SNS)**, and generic payloads into unified `Incident` records (`id`, `service`, `source`, `severity`, `title`, `description`, `tags`, `started_at`, `raw`). Endpoints enforce `X-Webhook-Secret` matching `WEBHOOK_SECRET` (default `dev-secret`).
- **OTLP / OpenTelemetry Receiver (`POST /v1/logs`)**: Minimal OTLP/HTTP JSON receiver persisting telemetry into `audit/ingested_logs.jsonl`, queried alongside local `app.log` by the log collector.
- **Service Registry (`services.yaml`)**: Defines service catalog with ownership, repository links, and risk tiers (e.g., `checkout`, `payment-gateway`, `auth`). Incidents carry service metadata and allow dashboard filtering.
- **Policy Engine (`agent/policy.py` & `policies.yaml`)**: Evaluates proposed fixes against risk tiers (`low`, `medium`, `high`), confidence thresholds, and hourly auto-apply limits. Returns `AUTO_APPLY`, `NEEDS_APPROVAL`, or `BLOCKED` with human-readable rationale.
- **Tamper-Evident Audit Log (`agent/audit.py`)**: Append-only JSONL log (`audit/audit.log`) secured by deterministic SHA-256 cryptographic hash chaining. Validated via `GET /api/audit/verify`.
- **Automated & Manual Rollbacks (`agent/api.py`)**: Takes pre-remediation state and file snapshots before every action. Automatically rolls back if post-fix verification fails (errors remain or p95 degrades past threshold), and exposes a manual rollback button on the dashboard (`POST /api/rollback`).
- **Testing & Tooling (`tools/send_alert.py` & `samples/`)**: CLI helper to dispatch realistic sample payloads (`datadog.json`, `sentry.json`, `prometheus.json`, `cloudwatch.json`, `generic.json`) into the live pipeline.

## Integrations Setup

The agent supports real production integrations that degrade gracefully with clear "Not configured" status chips when credentials are not provided:

### 1. GitHub Pull Requests
- **Environment Variable**: `GITHUB_TOKEN`
- **Behavior**: When an automated code fix is approved, pushes fix branch `fix/<incident-id>` to the git remote (never pushes to `main`) and creates a Pull Request via GitHub REST API.
- **PR Metadata**: Automatically attaches labels `auto-fix` and the incident severity (`critical`, `warning`), records PR URL in audit trail, and generates an exhaustive 10-section PR markdown body (root cause, unified diff, pytest sandbox results, production verification metrics, audit hash, and rollback commands).
- **Graceful Fallback**: Without a token, commits to the local branch and returns compare URL + full generated PR markdown body.

### 2. Telegram Interactive Approval Bot
- **Environment Variables**: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
- **Behavior**: Uses Telegram Bot API with a background long-polling thread (`getUpdates`) — requires zero public URLs or reverse tunnels.
- **Allowlist Security**: Strictly enforces chat allowlist matching `TELEGRAM_CHAT_ID`; silently ignores all messages from unauthorized chats.
- **Human-in-the-Loop Workflow**: When an incident reaches `NEEDS_APPROVAL`, sends an alert message with service name, source badge, root cause, action, policy reasons, confidence, and inline buttons `[Approve]` `[Reject]` `[Details]`.
- **Live Updates**: Pressing a button triggers remediation, logs the event in the audit chain as `human:telegram:<username>`, edits the Telegram message to display verified before/after production metrics, and provides a `[Rollback]` button.

### 3. n8n Workflow Hooks
- **Environment Variables**: `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET` (optional, defaults to `WEBHOOK_SECRET`)
- **Behavior**: Dispatches JSON events on incident lifecycle transitions (`incident_opened`, `approval_needed`, `approved`, `applied`, `verified`, `rolled_back`).
- **Cryptographic Signing**: Every webhook request includes HMAC-SHA256 headers (`X-N8N-Signature: sha256=<hmac>` and `X-Signature-SHA256: <hmac>`).
- **Importable Workflow**: `integrations/n8n/alert-to-agent.json` connects incoming alerts to `/api/ingest/generic` and conditionally alerts Telegram when human approval is required. See `integrations/n8n/README.md`.

### 4. Research with Olostep
- **Environment Variable**: `OLOSTEP_API_KEY`
- **Behavior**: During diagnosis and code-fix proposals (`agent/research.py`), builds a targeted query from error class, service, and symptom and calls Olostep's `POST /v1/searches`, `POST /v1/answers`, and `POST /v1/scrapes` endpoints (8s timeout). Results are cached per query in `data/research_cache.json` and top 3 sources (`title`, `url`, `snippet`) are attached to `diagnosis.research_sources`.
- **Visibility & Audit**: Displayed as a clickable **Sources consulted** list under Diagnosis and CodeFix cards in the dashboard, included under `## References` in generated GitHub PR bodies (`agent/pr_body.py`) and `incident_reports/<id>.md`, surfaced on `/api/integrations`, and logged in the audit chain as `research_performed` (never logging secrets).
- **Graceful Fallback**: When `OLOSTEP_API_KEY` is missing or a lookup fails, falls back to `"research unavailable"` so incident diagnosis and remediation continue uninterrupted.

### 5. MCP server
- **Architecture**: `agent/mcp_server.py` implements an official `mcp` Python SDK (`FastMCP`/`MCPServer`) server over `stdio` transport (`python -m agent.mcp_server`). It exposes read-only incident, evidence, memory + Olostep search, and audit verification tools alongside a **propose-only** remediation queue (`data/approval_queue.json`).
- **Approval Queue Rule**: MCP clients (Claude Desktop, Antigravity) can inspect state and call `propose_fix` to queue a proposal (`NEEDS_APPROVAL`), **never apply or approve a fix**. Execution still requires explicit human approval through the Dashboard or Telegram bot, enforced by `agent/policy.py`. Every MCP invocation is recorded in `audit/audit.log` with actor `mcp:<tool>`.
- **Setup**: See [docs/mcp.md](docs/mcp.md) for `claude_desktop_config.json` configuration and standalone usage.



## How We Measure (Memory vs No-Memory Benchmark)

The benchmark runner (`python -m benchmark.run`) executes an honest, controlled comparison across **5 seeds (`1–5`)** between two arms: **Memory OFF** and **Memory ON** (you can also run a single seed with `--rounds 3 --seed 42`).

- **Shuffled Baseline Ordering (5 Seeds)**: The offline baseline's wrong-first action order is a fixed heuristic (`agent/diagnose.py`), not a claim about real-world runbook ordering. We shuffled each fault's candidate action order deterministically across 5 seeds (`1–5`) to check that the memory benefit is not an artifact of one hardcoded ordering.
- **Identical Reasoning (Zero Rigging)**: Within each seed, both Memory OFF and Memory ON receive the exact same shuffled heuristic order and apply identical evidence-based priors. Neither arm has code branching on `use_memory` inside the reasoning logic.
- **Memory is the Only Difference**: The Memory ON arm recalls past incidents matching the error/symptom signature from an isolated memory store (`benchmark_memory_on.json`), prioritizing actions that worked and pruning actions that failed. The Memory OFF arm starts fresh every time (`benchmark_memory_off.json` is never read).
- **Session Context**: Within a single incident attempt loop, both arms may exclude actions already attempted in that immediate incident session (session context != cross-incident memory).
- **Simulated Seconds & Caveats**: All recovery times are **simulated seconds** on the local FastAPI demo service (`demo_app`), where network conditions and database concurrency are simulated in-process; production environments would introduce variable latency noise and multi-service dependencies.

Run benchmark via CLI:
```bash
python -m benchmark.run                  # 3 rounds across seeds 1-5 (shuffled baseline)
python -m benchmark.run --rounds 3 --seed 42   # single-seed run
```
Or open the **Benchmark** tab directly in the dashboard UI.

## Run

### 1. Docker Quick Start (Recommended, Port `8001`)
```bash
cp .env.example .env        # optional: add GEMINI_API_KEY, OLOSTEP_API_KEY, TELEGRAM_BOT_TOKEN, etc.
docker compose up --build   # builds dashboard/ + starts demo_app (:8000) & agent API (:8001)
# Open http://localhost:8001
```
Serves the built **Incident Command Center** dashboard at `/` and all `/api` endpoints on port `8001` (`$PORT`).

### 2. Local Dev (Windows with `run.bat`)
1. Install Node.js (LTS) from nodejs.org if you don't have it.
2. *(Optional, real LLM)* In `cmd`: `set GEMINI_API_KEY=your_key`
3. In the same `cmd`, from this folder: `run.bat`
4. Starts `demo_app` (`:8000`), `agent.api` (`:8001`), and the Vite dev server on http://localhost:5173 (local dev only).

Without `GEMINI_API_KEY`, the agent uses the offline heuristic fallback so the demo still runs.

## Run Tests

124 automated tests covering enforced approval (`403`), the safety validator, the audit tamper test, and benchmark consistency:

```bash
pytest tests/ -v
```

## Layout

- `dashboard/` — **Incident Command Center** React UI (served on port `8001` in Docker/production; Vite dev server on `5173` only in local dev)
- `demo_app/` — Simulated FastAPI checkout service with 6 infra faults, 3 code bugs, and remediation endpoints (port `8000`)
- `agent/` — Collector, Gemini/offline diagnosis, deterministic safety validator, Olostep research, SQLite memory, policy engine, remediation & verification (`core.py`, `codefix.py`), SHA-256 audit chain, business impact calculator, and FastAPI server (`api.py`, port `8001`)
- `benchmark/` — Controlled A/B benchmark runner (`run.py`), metrics calculator, and exported results (`results.json`, `results.csv`)
- `tests/` — Pytest suite (124 tests) covering faults, enforced approval, safety validation, audit tamper detection, and benchmark consistency
- `seed/`, `samples/`, `tools/`, `integrations/`, `docs/` — Seeded demo memory, sample alert payloads + CLI sender, n8n workflow, and architecture/deploy/MCP docs
- Root files — `start.py` (single-port production entrypoint), `run.bat` (Windows local dev launcher), `policies.yaml`, `services.yaml`, `Dockerfile`, `docker-compose.yml`, `render.yaml`

## Known Limitations

- Simulated checkout service (`demo_app/`) rather than a live production cluster.
- Single service per incident (no cross-service cascading dependency graph yet).
- SQLite memory (single-node local persistence rather than a distributed store).
- No multi-tenant auth yet (uses optional single-token `API_TOKEN` and `DEMO_MODE` guards).
