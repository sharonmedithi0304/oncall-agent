# System Architecture

OnCall AI closes the loop from multi-source alert ingestion and root-cause research to policy-gated remediation, production SLO verification, and tamper-evident audit logging.

```mermaid
flowchart LR
    subgraph Sources["Alert & Telemetry Sources"]
        DD["Datadog"]
        Sentry["Sentry"]
        Prom["Prometheus"]
        CW["CloudWatch"]
        OTLP["OTLP Logs"]
        N8N["n8n Workflows"]
    end

    Sources --> Ingest["Ingest & Normalize<br/>(agent/ingest.py)"]
    Ingest --> Detect["Detect Anomaly<br/>(Watcher / Webhook)"]
    Detect --> Evidence["Collect Evidence<br/>(agent/collect.py)"]

    Evidence --> Research["Olostep Research<br/>(agent/research.py)"]
    Evidence --> Recall["Memory Recall<br/>(agent/memory.py)"]

    Research --> Diagnose["Diagnose<br/>(Gemini LLM / Offline Heuristic)"]
    Recall --> Diagnose

    Diagnose --> Policy["Policy Engine<br/>(agent/policy.py)"]

    Policy --> Approval{"Approval Gate"}
    Approval -->|Dashboard| Apply
    Approval -->|Telegram Bot| Apply
    Approval -->|MCP propose-only| Approval

    Apply["Apply Fix<br/>Config Fix or Code Fix in Sandbox<br/>(agent/core.py & agent/codefix.py)"] --> Verify["Verify Recovery<br/>Traffic Burst & SLO Check"]

    Verify -->|Healthy| Memory["Update Memory<br/>(worked=true)"]
    Verify -->|Unhealthy| Rollback["Auto Rollback<br/>Restore Snapshot"]
    Rollback --> MemoryFail["Update Memory<br/>(worked=false)"]

    Ingest -.-> Audit["SHA-256 Hash-Chained Audit<br/>(agent/audit.py)"]
    Policy -.-> Audit
    Apply -.-> Audit
    Verify -.-> Audit
    Rollback -.-> Audit
```

## Why This Is Safe

1. **Policy Risk Tiers (`agent/policy.py` & `policies.yaml`)**
   Every proposed action is classified into `low`, `medium`, or `high` risk tiers and checked against confidence thresholds and hourly auto-apply limits. Only low-risk, high-confidence actions can auto-apply; medium/high-risk changes (including all source-code patches) always return `NEEDS_APPROVAL`, and blocked patterns return `BLOCKED`.
2. **Human Approval for High-Risk Changes & Propose-Only MCP**
   Source-code fixes and medium/high-risk remediations require explicit human sign-off via the Dashboard or an allowlisted `TELEGRAM_CHAT_ID` user in Telegram. External AI agents connected over MCP (`agent/mcp_server.py`) can inspect telemetry and call `propose_fix`, which strictly queues proposals as `NEEDS_APPROVAL` and exposes zero apply/approve/rollback tools.
3. **Sandbox Pre-Verification & Whitelist (`agent/codefix.py`)**
   Code patches are restricted by a path whitelist to `demo_app/` only and executed inside an isolated temporary sandbox where `pytest` must fail before the patch and pass after the patch before a proposal is even presented.
4. **Tamper-Evident Hash-Chained Audit Log (`agent/audit.py`)**
   Every lifecycle event (`ingested`, `detected`, `diagnosed`, `research_performed`, `policy_decision`, `approved`, `rejected`, `applied`, `verified`, `rolled_back`) is appended to `audit.log` with a deterministic SHA-256 `hash` linking `prev_hash`, verifiable at `GET /api/audit/verify`.
5. **Pre-Fix Snapshots & Automatic Rollback (`agent/api.py`)**
   Before applying any infrastructure or code change, the agent captures a state/file snapshot. If the post-fix verification traffic burst fails SLO thresholds (`errors > 0` or `p95_ms` over limit), the agent automatically restores the snapshot and logs `rolled_back`.
6. **Public `DEMO_MODE=true` Guards**
   When hosted publicly, `DEMO_MODE=true` disables all remote git pushes and GitHub PR creation, enforces a 30 write-requests/minute per-IP rate limit on `/api`, rejects webhook ingestion unless a non-default `WEBHOOK_SECRET` is configured, and auto-resets demo state every 30 minutes.
