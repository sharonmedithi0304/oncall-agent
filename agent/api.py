import os, sys, threading, time, urllib.request, uuid, json, shutil, hmac
from typing import Optional
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, HTTPException, Body, Request, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
import core, memory, diagnose as dg, codefix, ingest, policy, audit, telegram_bot, n8n, research, impact, approvals, validator

APP_VERSION = "1.0.0"
_START_TIME = time.time()
DASHBOARD_DIST = os.path.join(ROOT_DIR, "dashboard", "dist")

WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "dev-secret")


def is_demo_mode() -> bool:
    return str(os.environ.get("DEMO_MODE", "")).strip().lower() in ("1", "true", "yes", "on")


def _get_env_webhook_secret() -> str:
    return (os.environ.get("WEBHOOK_SECRET") or "").strip()


if is_demo_mode() and (not _get_env_webhook_secret() or _get_env_webhook_secret() == "dev-secret"):
    print("[WARNING] DEMO_MODE=true without custom WEBHOOK_SECRET; webhook ingest (/api/ingest/*) is disabled and refuses 'dev-secret'.")
elif "WEBHOOK_SECRET" not in os.environ:
    print("[WARNING] WEBHOOK_SECRET not set in environment, defaulting to 'dev-secret'")

INCIDENTS = []
watcher_lock = threading.Lock()
approval_lock = threading.Lock()
INCIDENT_COOLDOWNS = {}  # key -> timestamp
COOLDOWN_SECONDS = 60.0

SNAPSHOTS = {}
snapshot_lock = threading.Lock()

CURRENT_CODEFIX = {
    "proposal": None,
    "approved": False,
    "result": None,
}
codefix_lock = threading.Lock()

BENCHMARK_STATUS = {
    "running": False,
    "completed": 0,
    "total": 0,
    "percent": 0.0,
    "arm": None,
    "fault": None,
    "round": None,
    "error": None,
}
benchmark_lock = threading.Lock()


RATE_LIMIT_MAX_WRITES = 30
RATE_LIMIT_WINDOW_S = 60.0
_RATE_LIMIT_BUCKETS = {}
_rate_limit_lock = threading.Lock()
DEMO_RESET_INTERVAL_S = 30 * 60


def reset_rate_limiter():
    """Clear in-memory write rate limit buckets (used in tests and resets)."""
    with _rate_limit_lock:
        _RATE_LIMIT_BUCKETS.clear()


def _client_ip(request: Request) -> str:
    xff = request.headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def verify_webhook_secret(request: Request):
    """Enforce X-Webhook-Secret header authentication."""
    env_secret = _get_env_webhook_secret()
    if is_demo_mode():
        if not env_secret or env_secret == "dev-secret":
            print("[WARNING] Webhook ingest refused in DEMO_MODE: WEBHOOK_SECRET must be set to a non-default secret.")
            raise HTTPException(
                503,
                "Webhook ingest disabled in DEMO_MODE: WEBHOOK_SECRET must be set and cannot be 'dev-secret'",
            )
        expected = env_secret
    else:
        expected = env_secret or WEBHOOK_SECRET

    secret = request.headers.get("X-Webhook-Secret")
    if not secret or secret != expected:
        raise HTTPException(401, "Invalid or missing X-Webhook-Secret header")


def take_snapshot(incident_id: str, fix_type: str = "infrastructure"):
    with snapshot_lock:
        if fix_type == "codefix":
            target_path = getattr(codefix, "TARGET", None) or os.path.join(ROOT_DIR, "demo_app", "checkout_logic.py")
            content = ""
            if os.path.exists(target_path):
                with open(target_path, "r", encoding="utf-8") as f:
                    content = f.read()
            SNAPSHOTS[incident_id] = {
                "type": "codefix",
                "file_path": target_path,
                "content": content,
                "timestamp": time.time(),
            }
        else:
            state = {}
            try:
                state = core.status() if hasattr(core, "status") else {}
            except Exception:
                pass
            SNAPSHOTS[incident_id] = {
                "type": "infrastructure",
                "state": state,
                "timestamp": time.time(),
            }


def execute_rollback(incident_id: str, actor: str = "system:auto_rollback", reason: str = ""):
    with snapshot_lock:
        snapshot = SNAPSHOTS.get(incident_id)

    rolled_back_type = "infrastructure"
    if snapshot and snapshot.get("type") == "codefix":
        file_path = snapshot.get("file_path")
        content = snapshot.get("content")
        if file_path and content:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(content)
        if hasattr(codefix, "hot_reload_demo_app"):
            codefix.hot_reload_demo_app()
        rolled_back_type = "codefix"
    else:
        try:
            core.reset()
        except Exception as ex:
            import traceback
            print(f"[watcher exception] {ex}\n{traceback.format_exc()}")

    audit.record_audit_event(
        "rolled_back",
        incident_id=incident_id,
        actor=actor,
        details={"reason": reason, "type": rolled_back_type, "has_snapshot": bool(snapshot)},
    )

    with watcher_lock:
        now = time.time()
        for inc in INCIDENTS:
            if inc.get("id") == incident_id:
                inc["state"] = "ROLLED_BACK"
                inc["status"] = "rolled_back"
                inc["rollback_reason"] = reason
                inc["resolved_at"] = now
                svc = inc.get("service", "checkout")
                sig = inc.get("signature")
                if sig:
                    INCIDENT_COOLDOWNS[f"{svc}:{sig}"] = now
                INCIDENT_COOLDOWNS[svc] = now

    return {"status": "rolled_back", "incident_id": incident_id, "type": rolled_back_type, "reason": reason}


def _ping():
    try:
        urllib.request.urlopen(urllib.request.Request(core.BASE + "/checkout", method="POST"), timeout=10)
    except Exception:
        pass


def _traffic():
    while True:
        threading.Thread(target=_ping, daemon=True).start()
        time.sleep(0.8)


def _watcher():
    consecutive_degraded = 0
    while True:
        time.sleep(2)
        try:
            m = core.status()
            degraded = (m.get("p95_ms", 0) > 500) or (m.get("errors", 0) > 0) or bool(m.get("active_faults"))
            if degraded:
                consecutive_degraded += 1
            else:
                consecutive_degraded = 0

            # If p95>500ms or errors>0 for 3 consecutive polls, open an incident and run diagnose automatically
            if consecutive_degraded >= 3:
                with watcher_lock:
                    service = "checkout"
                    now = time.time()

                    # Deduplication 1: Check if an incident is currently active / open
                    has_open = any(
                        inc.get("state") in ["OPEN", "APPROVED", "APPLIED"]
                        or inc.get("status") in ["detected", "codefix_proposed", "OPEN"]
                        for inc in INCIDENTS
                    )
                    if has_open:
                        continue

                    # Compute fault signature
                    tb = codefix.parse_traceback()
                    if tb:
                        sig = f"codefix:{tb.get('exception')}:{tb.get('file')}"
                    else:
                        active = m.get("active_faults") or []
                        if active:
                            sig = f"fault:{active[0]}"
                        else:
                            sig = f"telemetry:{'p95' if m.get('p95_ms', 0) > 500 else 'err'}"

                    # Deduplication 2: Check 60s cooldown after resolution / rejection
                    cooldown_key = f"{service}:{sig}"
                    last_closed = max(
                        INCIDENT_COOLDOWNS.get(cooldown_key, 0),
                        INCIDENT_COOLDOWNS.get(service, 0),
                    )
                    if (now - last_closed) < COOLDOWN_SECONDS:
                        continue

                    inc_id = f"inc-{uuid.uuid4().hex[:6]}"
                    inc = {
                        "id": inc_id,
                        "service": service,
                        "signature": sig,
                        "source": "auto_detected",
                        "severity": "critical",
                        "title": "Automated SLO Degradation Alert",
                        "description": f"Consecutive degradation observed: p95={m.get('p95_ms', 0)}ms, errors={m.get('errors', 0)}",
                        "tags": ["service:checkout", "source:watcher", f"signature:{sig}"],
                        "started_at": now,
                        "created_at": now,
                        "state": "OPEN",
                        "status": "detected",
                        "notified": False,
                        "detection_snapshot": {
                            "p95_ms": m.get("p95_ms", 0),
                            "errors": m.get("errors", 0),
                        },
                        "diagnosis": None,
                        "evidence": None,
                        "type": "codefix" if tb else "infrastructure",
                        "codefix_proposal": None,
                        "policy_decision": None,
                    }
                    core.INCIDENT["started"] = now
                    core.INCIDENT["wrong_attempts"] = 0

                    # Log detected event
                    audit.record_audit_event(
                        "detected",
                        incident_id=inc_id,
                        actor="system:watcher",
                        details={"p95_ms": m.get("p95_ms"), "errors": m.get("errors")},
                    )

                    # Check if evidence contains traceback -> route to codefix pipeline
                    if tb:
                        inc["type"] = "codefix"
                        inc["status"] = "codefix_proposed"
                        try:
                            proposal = codefix.propose(incident_id=inc_id, service=service)
                            proposal["incident_id"] = inc_id
                            appr = approvals.issue_approval(
                                inc_id,
                                "codefix",
                                evidence=proposal.get("traceback_info") or proposal,
                                payload=approvals.codefix_payload(proposal),
                            )
                            proposal["approval_id"] = appr["approval_id"]
                            inc["approval_id"] = appr["approval_id"]
                            inc["codefix_proposal"] = proposal
                            pol = policy.evaluate_policy(
                                action="codefix",
                                confidence=0.90,
                                is_codefix=True,
                                memory_matches=memory.recall({"codefix": True, "code_exception": tb.get("exception"), "code_file": tb.get("file")}),
                            )
                            inc["policy_decision"] = pol
                            audit.record_audit_event("diagnosed", incident_id=inc_id, actor="agent:codefix", details={"summary": proposal.get("summary")})
                            audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol)
                            if not inc.get("notified") and pol.get("decision") == "NEEDS_APPROVAL":
                                inc["notified"] = True
                                telegram_bot.notify_needs_approval(inc)
                            with codefix_lock:
                                CURRENT_CODEFIX["proposal"] = proposal
                                CURRENT_CODEFIX["approved"] = False
                                CURRENT_CODEFIX["result"] = None
                                CURRENT_CODEFIX["incident_id"] = inc_id
                        except Exception as e:
                            print(f"[watcher] auto-codefix failed: {e}")
                    else:
                        # Run diagnose automatically without applying the fix (wait for human approval)
                        try:
                            ev, d = dg.diagnose(use_memory=True, service=service, incident_id=inc_id)
                            inc["evidence"] = ev
                            inc["diagnosis"] = d
                            pol = policy.evaluate_policy(
                                action=d.get("action", "unknown"),
                                confidence=d.get("confidence", 0.7),
                                evidence=ev,
                                memory_matches=memory.recall(ev),
                            )
                            d["policy_decision"] = pol
                            inc["policy_decision"] = pol
                            appr = approvals.issue_approval(inc_id, d.get("action", "unknown"), evidence=ev)
                            d["approval_id"] = appr["approval_id"]
                            inc["approval_id"] = appr["approval_id"]
                            audit.record_audit_event("diagnosed", incident_id=inc_id, actor="agent:diagnose", details={"action": d.get("action"), "root_cause": d.get("root_cause")})
                            audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol)
                            if not inc.get("notified") and pol.get("decision") == "NEEDS_APPROVAL":
                                inc["notified"] = True
                                telegram_bot.notify_needs_approval(inc)
                        except Exception as e:
                            print(f"[watcher] auto-diagnose failed: {e}")

                    INCIDENTS.append(inc)
        except Exception as ex:
            import traceback
            print(f"[watcher exception] {ex}\n{traceback.format_exc()}")


def _run_benchmark_task(rounds=3, seed=42, seeds=None):
    from benchmark.run import run_benchmark
    def _cb(p):
        with benchmark_lock:
            BENCHMARK_STATUS.update(p)

    try:
        run_benchmark(rounds=rounds, seed=seed, seeds=seeds, fast=True, progress_callback=_cb)
        with benchmark_lock:
            BENCHMARK_STATUS["running"] = False
            BENCHMARK_STATUS["percent"] = 100.0
    except Exception as e:
        with benchmark_lock:
            BENCHMARK_STATUS["running"] = False
            BENCHMARK_STATUS["error"] = str(e)


_watcher_thread = None
_traffic_thread = None
_demo_reset_thread = None


def _demo_auto_reset_loop():
    last_reset = time.monotonic()
    while True:
        time.sleep(30)
        if not is_demo_mode():
            last_reset = time.monotonic()
            continue
        if (time.monotonic() - last_reset) >= DEMO_RESET_INTERVAL_S:
            last_reset = time.monotonic()
            try:
                print("[DEMO_MODE] Auto-resetting demo data (30-minute interval)")
                reset_demo_data()
                try:
                    core.reset()
                except Exception:
                    pass
            except Exception as exc:
                print(f"[DEMO_MODE] Auto-reset failed: {exc}")


def ensure_demo_reset_started():
    global _demo_reset_thread
    if is_demo_mode():
        if _demo_reset_thread is None or not _demo_reset_thread.is_alive():
            _demo_reset_thread = threading.Thread(target=_demo_auto_reset_loop, daemon=True)
            _demo_reset_thread.start()


def ensure_watcher_started():
    global _watcher_thread
    if _watcher_thread is None or not _watcher_thread.is_alive():
        _watcher_thread = threading.Thread(target=_watcher, daemon=True)
        _watcher_thread.start()


def ensure_traffic_started():
    global _traffic_thread
    if os.environ.get("LIVE_TRAFFIC", "1") == "1":
        if _traffic_thread is None or not _traffic_thread.is_alive():
            _traffic_thread = threading.Thread(target=_traffic, daemon=True)
            _traffic_thread.start()


@asynccontextmanager
async def lifespan(app):
    memory.ensure_demo_seeded()
    ensure_traffic_started()
    ensure_watcher_started()
    ensure_demo_reset_started()
    telegram_bot.start_bot_polling()
    yield
    telegram_bot.stop_bot_polling()


app = FastAPI(title="On-call agent API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def get_api_token() -> str:
    return (os.environ.get("API_TOKEN") or "").strip()


@app.middleware("http")
async def demo_rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    is_write = request.method not in ("GET", "HEAD", "OPTIONS")

    # Optional API_TOKEN bearer protection for write endpoints (unset in open demo mode)
    api_token = get_api_token()
    if (
        api_token
        and is_write
        and path.startswith("/api")
        and not path.startswith("/api/ingest/")
        and path != "/api/business-impact/calculate"
    ):
        auth_header = request.headers.get("Authorization") or ""
        prefix = "Bearer "
        supplied = auth_header[len(prefix):].strip() if auth_header.startswith(prefix) else ""
        if not supplied or not hmac.compare_digest(supplied, api_token):
            return JSONResponse(
                status_code=401,
                content={"detail": "Unauthorized: missing or invalid Authorization: Bearer <token>"},
            )

    if (
        is_demo_mode()
        and path.startswith("/api")
        and is_write
    ):
        ip = _client_ip(request)
        now = time.monotonic()
        cutoff = now - RATE_LIMIT_WINDOW_S
        with _rate_limit_lock:
            bucket = [ts for ts in _RATE_LIMIT_BUCKETS.get(ip, []) if ts > cutoff]
            if len(bucket) >= RATE_LIMIT_MAX_WRITES:
                _RATE_LIMIT_BUCKETS[ip] = bucket
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded (max 30 write requests per minute in DEMO_MODE)."},
                )
            bucket.append(now)
            _RATE_LIMIT_BUCKETS[ip] = bucket
    return await call_next(request)


# Also ensure background workers run even if lifespan is not triggered by host server
memory.ensure_demo_seeded()
ensure_traffic_started()
ensure_watcher_started()
ensure_demo_reset_started()
telegram_bot.start_bot_polling()


# ==============================================================================
# ALERT INGESTION & OTLP LOGS
# ==============================================================================

@app.post("/api/ingest/alert")
@app.post("/api/ingest/{source}")
async def ingest_alert(request: Request, source: str = "generic", body: dict = Body(...)):
    """
    Ingest external alerts (Datadog, Sentry, Prometheus, CloudWatch, Generic).
    Requires X-Webhook-Secret header.
    Normalizes to Incident model, logs audit events, runs diagnosis, evaluates policy,
    and auto-applies fix if policy allows.
    """
    verify_webhook_secret(request)
    incident_obj = ingest.normalize_alert(source, body)
    inc_data = incident_obj.to_dict()

    inc_id = inc_data["id"]
    now = time.time()
    inc_data["started_at"] = now
    inc_data["created_at"] = now
    inc_data["state"] = "OPEN"
    inc_data["status"] = "detected"
    inc_data["notified"] = False
    m_snap = {}
    try:
        m_snap = core.status() if hasattr(core, "status") else {}
    except Exception:
        pass
    inc_data["detection_snapshot"] = {
        "p95_ms": m_snap.get("p95_ms", 0),
        "errors": m_snap.get("errors", 0),
    }
    inc_data["type"] = "infrastructure"
    inc_data["diagnosis"] = None
    inc_data["evidence"] = None
    inc_data["codefix_proposal"] = None
    inc_data["policy_decision"] = None

    core.INCIDENT["started"] = now
    core.INCIDENT["wrong_attempts"] = 0

    # 1. Audit event: ingested
    audit.record_audit_event(
        "ingested",
        incident_id=inc_id,
        actor=f"webhook:{source}",
        details={
            "title": incident_obj.title,
            "service": incident_obj.service,
            "severity": incident_obj.severity,
            "source": incident_obj.source,
            "tags": incident_obj.tags,
        },
    )

    # 2. Audit event: detected
    audit.record_audit_event(
        "detected",
        incident_id=inc_id,
        actor=f"webhook:{source}",
        details={"service": incident_obj.service, "title": incident_obj.title},
    )

    # Check for code traceback
    tb = codefix.parse_traceback()
    if tb:
        inc_data["type"] = "codefix"
        inc_data["status"] = "codefix_proposed"
        try:
            proposal = codefix.propose(incident_id=inc_id, service=incident_obj.service)
            appr = approvals.issue_approval(
                inc_id,
                "codefix",
                evidence=proposal.get("traceback_info") or proposal,
                payload=approvals.codefix_payload(proposal),
            )
            proposal["approval_id"] = appr["approval_id"]
            inc_data["approval_id"] = appr["approval_id"]
            inc_data["codefix_proposal"] = proposal
            pol = policy.evaluate_policy(
                action="codefix",
                confidence=0.90,
                is_codefix=True,
                memory_matches=memory.recall({"codefix": True, "code_exception": tb.get("exception"), "code_file": tb.get("file")}),
            )
            inc_data["policy_decision"] = pol
            audit.record_audit_event("diagnosed", incident_id=inc_id, actor="agent:codefix", details={"summary": proposal.get("summary")})
            audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol)
            if not inc_data.get("notified") and pol.get("decision") == "NEEDS_APPROVAL":
                inc_data["notified"] = True
                telegram_bot.notify_needs_approval(inc_data)
            with codefix_lock:
                CURRENT_CODEFIX["proposal"] = proposal
                CURRENT_CODEFIX["approved"] = False
                CURRENT_CODEFIX["result"] = None
                CURRENT_CODEFIX["incident_id"] = inc_id
        except Exception as e:
            print(f"[ingest] codefix propose failed: {e}")
    else:
        try:
            ev, d = dg.diagnose(use_memory=True, external_source=source, service=incident_obj.service, incident_id=inc_id)
            inc_data["evidence"] = ev
            inc_data["diagnosis"] = d

            mem_matches = memory.recall(ev)
            pol = policy.evaluate_policy(
                action=d.get("action", "unknown"),
                confidence=d.get("confidence", 0.7),
                evidence=ev,
                memory_matches=mem_matches,
                source=source,
                root_cause=d.get("root_cause"),
            )
            d["policy_decision"] = pol
            inc_data["policy_decision"] = pol
            appr = approvals.issue_approval(inc_id, d.get("action", "unknown"), evidence=ev)
            d["approval_id"] = appr["approval_id"]
            inc_data["approval_id"] = appr["approval_id"]

            audit.record_audit_event(
                "diagnosed",
                incident_id=inc_id,
                actor="agent:diagnose",
                details={"action": d.get("action"), "root_cause": d.get("root_cause"), "confidence": d.get("confidence")},
            )
            audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol)

            if not inc_data.get("notified") and pol.get("decision") == "NEEDS_APPROVAL":
                inc_data["notified"] = True
                telegram_bot.notify_needs_approval(inc_data)

            # Auto-apply if policy allows (must validate action and consume approval atomically)
            if pol.get("decision") == "AUTO_APPLY":
                chosen_action = d.get("action")
                if chosen_action not in core.ALLOWED_ACTIONS:
                    audit.record_audit_event(
                        "fix_rejected",
                        incident_id=inc_id,
                        actor="policy:auto",
                        details={"action": chosen_action, "reason": "Action not in ALLOWED_ACTIONS whitelist"},
                    )
                else:
                    ok_appr, reason_appr, _ = approvals.consume_approval(
                        appr["approval_id"],
                        action=chosen_action,
                        incident_id=inc_id,
                    )
                    if not ok_appr:
                        audit.record_audit_event(
                            "fix_rejected",
                            incident_id=inc_id,
                            actor="policy:auto",
                            details={"action": chosen_action, "approval_id": appr["approval_id"], "reason": reason_appr},
                        )
                    else:
                        policy.record_auto_applied_fix()
                        inc_data["state"] = "APPROVED"
                        audit.record_audit_event(
                            "approved",
                            incident_id=inc_id,
                            actor="policy:auto",
                            details={"action": chosen_action, "approval_id": appr["approval_id"]},
                        )
                        take_snapshot(inc_id, "infrastructure")

                        inc_data["state"] = "APPLIED"
                        audit.record_audit_event("applied", incident_id=inc_id, actor="policy:auto", details={"action": chosen_action})
                        t_fix_start = time.monotonic()
                        fix_res = core.apply_fix(chosen_action, d, ev, use_memory=True)
                        measured_dur = fix_res.get("seconds_to_resolve")
                        if measured_dur is None:
                            elapsed_s = round(time.monotonic() - t_fix_start, 2)
                            measured_dur = elapsed_s if elapsed_s >= 0.05 else None

                        recovered = fix_res.get("recovered", False)
                        before_m = fix_res.get("before", {})
                        after_m = fix_res.get("after", {})

                        p95_before = before_m.get("p95_ms") or 0
                        p95_after = after_m.get("p95_ms") or 0
                        errors_after = after_m.get("errors", 0)

                        # Auto-rollback only if unhealthy by absolute health definition or regressed after initial pass
                        slo_val = 200 if getattr(core, "FAST_MODE", False) else policy.get_slo_p95_ms()
                        healthy = (
                            not fix_res.get("regressed")
                            and policy.is_service_healthy(after_m, before_m, slo_p95_ms=slo_val)
                        )
                        if not healthy:
                            fail_reason = (
                                fix_res.get("failure_reason")
                                or f"Verification failed: {errors_after} errors, p95 {p95_after}ms"
                            )
                            audit.record_audit_event(
                                "verified",
                                incident_id=inc_id,
                                actor="system:verification",
                                details={
                                    "action": chosen_action,
                                    "recovered": False,
                                    "regressed": bool(fix_res.get("regressed")),
                                    "verified_twice": False,
                                    "reason": fail_reason,
                                    "duration_s": measured_dur,
                                    "before": before_m,
                                    "after": after_m,
                                },
                            )
                            execute_rollback(
                                inc_id,
                                actor="system:auto_rollback",
                                reason=fail_reason,
                            )
                            inc_data["state"] = "ROLLED_BACK"
                            inc_data["status"] = "failed" if fix_res.get("regressed") else "rolled_back"
                            inc_data["failure_reason"] = fail_reason
                            fix_res["recovered"] = False
                            fix_res["auto_rolled_back"] = True
                            fix_res["failure_reason"] = fail_reason
                            inc_data["fix_result"] = fix_res
                        elif recovered:
                            proof = impact.compute_incident_proof(d, use_memory=True)
                            fix_res.update(proof)
                            fix_res.setdefault("verified_twice", True)
                            audit.record_audit_event(
                                "verified",
                                incident_id=inc_id,
                                actor="system:verification",
                                details={
                                    "action": chosen_action,
                                    "recovered": True,
                                    "verified_twice": bool(fix_res.get("verified_twice", True)),
                                    "duration_s": measured_dur,
                                    "before": before_m,
                                    "after": after_m,
                                    "wrong_attempts_avoided": proof["wrong_attempts_avoided"],
                                    "skipped_failed_actions": proof["skipped_failed_actions"],
                                },
                            )
                            inc_data["state"] = "VERIFIED"
                            inc_data["status"] = "VERIFIED"
                            inc_data["resolved_at"] = time.time()
                            inc_data["fix_result"] = fix_res
        except Exception as e:
            print(f"[ingest] diagnose failed: {e}")

    with watcher_lock:
        INCIDENTS.append(inc_data)

    return {"status": "ingested", "incident": inc_data, "policy": inc_data.get("policy_decision")}


@app.post("/v1/logs")
def receive_otlp_logs(payload: dict = Body(...)):
    """OTLP/HTTP JSON logs receiver."""
    count = ingest.ingest_otlp_logs(payload)
    return {"status": "accepted", "records_ingested": count}


# ==============================================================================
# AUDIT & POLICY ENDPOINTS
# ==============================================================================

@app.get("/api/audit")
def get_audit(incident_id: Optional[str] = Query(None)):
    """Return append-only audit trail, optionally filtered by incident_id."""
    return audit.get_audit_log(incident_id)


@app.get("/api/audit/verify")
def verify_audit():
    """Verify cryptographic hash-chain integrity of audit log."""
    return audit.verify_audit_chain()


@app.post("/api/audit/tamper-test")
def tamper_test_audit():
    """Copy audit log to temp file, alter one entry in copy, verify copy without modifying real log."""
    return audit.run_tamper_test()


@app.get("/api/policies")
def list_policies():
    """List loaded policies and risk tiers."""
    return policy.load_policies()


@app.get("/api/services")
def list_services():
    """List registered services from services.yaml."""
    return ingest.load_services()


@app.post("/api/rollback")
def rollback_fix(body: dict = Body(default={})):
    """Manual rollback endpoint."""
    inc_id = body.get("incident_id")
    if not inc_id:
        with watcher_lock:
            if INCIDENTS:
                inc_id = INCIDENTS[-1].get("id")
    if not inc_id:
        inc_id = "inc-active"

    actor = body.get("actor", "human:operator")
    reason = body.get("reason", "Manual rollback requested via dashboard")
    return execute_rollback(inc_id, actor=actor, reason=reason)


@app.post("/api/reject")
def reject_incident_endpoint(body: dict = Body(default={})):
    """Reject/dismiss an open incident and record audit event."""
    inc_id = body.get("incident_id")
    if not inc_id:
        with watcher_lock:
            open_incs = [i for i in INCIDENTS if i.get("state", "OPEN") == "OPEN"]
            if open_incs:
                inc_id = open_incs[-1].get("id")
    if not inc_id:
        inc_id = "inc-manual"

    actor = body.get("actor", "human:operator")
    reason = body.get("reason", "Rejected via dashboard")
    return dismiss_incident(inc_id, actor=actor, reason=reason)


# ==============================================================================
# CORE CONTROL ENDPOINTS
# ==============================================================================

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": APP_VERSION,
        "demo_mode": is_demo_mode(),
        "uptime": round(time.time() - _START_TIME, 2),
    }


@app.get("/api/state")
def state():
    base = {
        "mode": dg.mode(),
        "memory_count": len(memory.load()),
        "has_codefix": bool(CURRENT_CODEFIX.get("proposal")),
        "demo_mode": is_demo_mode(),
    }
    try:
        return {"online": True, **base, **core.status()}
    except Exception:
        return {"online": False, **base}


@app.post("/api/break")
async def break_it(request: Request, fault: str = "pool_exhaustion"):
    try:
        body = await request.json()
        if isinstance(body, dict) and "fault" in body:
            fault = body["fault"]
    except Exception:
        pass

    try:
        return core.break_service(fault)
    except Exception as e:
        raise HTTPException(502, f"Demo service unreachable: {e}")


@app.post("/api/reset")
def reset():
    try:
        core.reset()
        with watcher_lock:
            for inc in INCIDENTS:
                if inc.get("status") in ["detected", "codefix_proposed"]:
                    inc["status"] = "dismissed"
        with codefix_lock:
            CURRENT_CODEFIX["proposal"] = None
            CURRENT_CODEFIX["approved"] = False
            CURRENT_CODEFIX["result"] = None
    except Exception as e:
        raise HTTPException(502, f"Demo service unreachable: {e}")
    return {"ok": True}


@app.post("/api/diagnose")
def diagnose(use_memory: bool = True, source: Optional[str] = None, force_offline: bool = False):
    ext_source = source
    open_inc_id = None
    svc = "checkout"
    with watcher_lock:
        open_incs = [i for i in INCIDENTS if i.get("status") in ["detected", "codefix_proposed"]]
        if open_incs:
            open_inc_id = open_incs[-1].get("id")
            svc = open_incs[-1].get("service", "checkout")
            if not ext_source and open_incs[-1].get("source") not in ["auto_detected", "watcher", None]:
                ext_source = open_incs[-1].get("source")

    inc_id = open_inc_id or f"inc-{uuid.uuid4().hex[:6]}"
    ev, d = dg.diagnose(
        use_memory,
        external_source=ext_source,
        service=svc,
        incident_id=inc_id,
        force_offline=force_offline,
    )
    if not ev.get("incident_detected") and not ext_source:
        raise HTTPException(400, "No incident evidence yet. Click 'Break service' first.")

    # Evaluate policy and attach to diagnosis
    mem_matches = memory.recall(ev) if use_memory else []
    pol = policy.evaluate_policy(
        action=d.get("action", "unknown"),
        confidence=d.get("confidence", 0.7),
        evidence=ev,
        memory_matches=mem_matches,
        source=ext_source,
        root_cause=d.get("root_cause"),
    )
    if d.get("validator_overrode") and pol.get("decision") == "AUTO_APPLY":
        pol = dict(pol)
        pol["decision"] = "NEEDS_APPROVAL"
        pol["reasons"] = list(pol.get("reasons") or []) + ["Validator overrode the model; human approval required."]
    d["policy_decision"] = pol

    appr = approvals.issue_approval(inc_id, d.get("action", "unknown"), evidence=ev)
    d["approval_id"] = appr["approval_id"]
    d["incident_id"] = inc_id

    # Associate with open incident if one exists
    associated_open = False
    with watcher_lock:
        open_incs = [i for i in INCIDENTS if i.get("status") in ["detected", "codefix_proposed"]]
        if open_incs:
            associated_open = True
            open_incs[-1]["diagnosis"] = d
            open_incs[-1]["evidence"] = ev
            open_incs[-1]["policy_decision"] = pol
            open_incs[-1]["approval_id"] = appr["approval_id"]

    audit.record_audit_event("diagnosed", incident_id=inc_id, actor="agent:diagnose", details={"action": d.get("action"), "root_cause": d.get("root_cause"), "approval_id": appr["approval_id"]})
    audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol)
    if associated_open and pol.get("decision") == "NEEDS_APPROVAL":
        with watcher_lock:
            for i in INCIDENTS:
                if i.get("id") == open_inc_id:
                    if not i.get("notified"):
                        i["notified"] = True
                        telegram_bot.notify_needs_approval(i)
                    break

    return {
        "evidence": ev,
        "diagnosis": d,
        "use_memory": use_memory,
        "policy": pol,
        "approval_id": appr["approval_id"],
        "incident_id": inc_id,
    }


@app.post("/api/diagnose/both")
def diagnose_both(source: Optional[str] = None, force_offline: bool = False):
    """Run Memory OFF and Memory ON diagnoses in parallel."""
    ext_source = source
    open_inc_id = None
    svc = "checkout"
    with watcher_lock:
        open_incs = [i for i in INCIDENTS if i.get("status") in ["detected", "codefix_proposed"]]
        if open_incs:
            open_inc_id = open_incs[-1].get("id")
            svc = open_incs[-1].get("service", "checkout")
            if not ext_source and open_incs[-1].get("source") not in ["auto_detected", "watcher", None]:
                ext_source = open_incs[-1].get("source")

    inc_id = open_inc_id or f"inc-{uuid.uuid4().hex[:6]}"
    both = dg.diagnose_both(
        external_source=ext_source,
        service=svc,
        incident_id=inc_id,
        force_offline=force_offline,
    )
    ev = both["evidence"]
    if not ev.get("incident_detected") and not ext_source:
        raise HTTPException(400, "No incident evidence yet. Click 'Break service' first.")

    d_off = both["off"]
    d_on = both["on"]

    pol_off = policy.evaluate_policy(
        action=d_off.get("action", "unknown"),
        confidence=d_off.get("confidence", 0.7),
        evidence=ev,
        memory_matches=[],
        source=ext_source,
        root_cause=d_off.get("root_cause"),
    )
    if d_off.get("validator_overrode") and pol_off.get("decision") == "AUTO_APPLY":
        pol_off = dict(pol_off)
        pol_off["decision"] = "NEEDS_APPROVAL"
        pol_off["reasons"] = list(pol_off.get("reasons") or []) + ["Validator overrode the model; human approval required."]
    d_off["policy_decision"] = pol_off

    mem_matches = memory.recall(ev)
    pol_on = policy.evaluate_policy(
        action=d_on.get("action", "unknown"),
        confidence=d_on.get("confidence", 0.7),
        evidence=ev,
        memory_matches=mem_matches,
        source=ext_source,
        root_cause=d_on.get("root_cause"),
    )
    if d_on.get("validator_overrode") and pol_on.get("decision") == "AUTO_APPLY":
        pol_on = dict(pol_on)
        pol_on["decision"] = "NEEDS_APPROVAL"
        pol_on["reasons"] = list(pol_on.get("reasons") or []) + ["Validator overrode the model; human approval required."]
    d_on["policy_decision"] = pol_on

    appr_off = approvals.issue_approval(inc_id, d_off.get("action", "unknown"), evidence=ev)
    appr_on = approvals.issue_approval(inc_id, d_on.get("action", "unknown"), evidence=ev)
    d_off["approval_id"] = appr_off["approval_id"]
    d_off["incident_id"] = inc_id
    d_on["approval_id"] = appr_on["approval_id"]
    d_on["incident_id"] = inc_id

    if open_inc_id:
        with watcher_lock:
            open_incs = [i for i in INCIDENTS if i.get("id") == open_inc_id]
            if open_incs:
                open_incs[-1]["diagnosis"] = d_on
                open_incs[-1]["evidence"] = ev
                open_incs[-1]["policy_decision"] = pol_on
                open_incs[-1]["approval_id"] = appr_on["approval_id"]
    audit.record_audit_event("diagnosed", incident_id=inc_id, actor="agent:diagnose", details={"action": d_on.get("action"), "root_cause": d_on.get("root_cause"), "approval_id": appr_on["approval_id"]})
    audit.record_audit_event("policy_decision", incident_id=inc_id, actor="policy:engine", details=pol_on)

    return {
        "evidence": ev,
        "incident_id": inc_id,
        "off": {
            "evidence": ev,
            "diagnosis": d_off,
            "use_memory": False,
            "policy": pol_off,
            "approval_id": appr_off["approval_id"],
            "incident_id": inc_id,
        },
        "on": {
            "evidence": ev,
            "diagnosis": d_on,
            "use_memory": True,
            "policy": pol_on,
            "approval_id": appr_on["approval_id"],
            "incident_id": inc_id,
        },
    }


def get_incident_by_id(inc_id: str) -> Optional[dict]:
    with watcher_lock:
        for inc in INCIDENTS:
            if inc.get("id") == inc_id:
                return inc
    return None


def dismiss_incident(inc_id: str, actor: str = "human:operator", reason: str = "") -> dict:
    with approval_lock:
        target_inc = None
        with watcher_lock:
            for inc in INCIDENTS:
                if inc.get("id") == inc_id:
                    target_inc = inc
                    break

        if target_inc:
            current_state = target_inc.get("state", "OPEN")
            if current_state != "OPEN":
                return {
                    "ok": False,
                    "status": "already_handled",
                    "message": f"Already handled: {current_state}",
                    "state": current_state,
                    "incident_id": inc_id,
                }
            target_inc["state"] = "REJECTED"
            target_inc["status"] = "rejected"
            target_inc["dismissed_by"] = actor
            target_inc["dismissed_reason"] = reason
            now = time.time()
            target_inc["resolved_at"] = now
            svc = target_inc.get("service", "checkout")
            sig = target_inc.get("signature")
            if sig:
                INCIDENT_COOLDOWNS[f"{svc}:{sig}"] = now
            INCIDENT_COOLDOWNS[svc] = now

        audit.record_audit_event("rejected", incident_id=inc_id, actor=actor, details={"reason": reason or "Dismissed"})
        try:
            import mcp_server
            mcp_server.update_approval_status(inc_id, "rejected", actor)
        except Exception:
            pass
        return {"status": "rejected", "incident_id": inc_id}


def apply_infra_fix(
    action: str,
    diag: dict,
    ev: dict,
    use_mem: bool = True,
    actor: str = "human:operator",
    inc_id: Optional[str] = None,
) -> dict:
    with approval_lock:
        target_inc = None
        with watcher_lock:
            if inc_id:
                for i in INCIDENTS:
                    if i.get("id") == inc_id:
                        target_inc = i
                        break
            if not target_inc:
                open_incs = [
                    i for i in INCIDENTS
                    if i.get("state") in ["OPEN", "APPROVED", "APPLIED"]
                    or i.get("status") in ["detected", "codefix_proposed", "OPEN"]
                ]
                if open_incs:
                    target_inc = open_incs[-1]
                    inc_id = target_inc.get("id")

        if not inc_id:
            inc_id = f"inc-{uuid.uuid4().hex[:6]}"

        if target_inc:
            current_state = target_inc.get("state", "OPEN")
            if current_state != "OPEN":
                return {
                    "ok": False,
                    "status": "already_handled",
                    "message": f"Already handled: {current_state}",
                    "state": current_state,
                    "recovered": current_state == "VERIFIED",
                    "incident_id": inc_id,
                }
            target_inc["state"] = "APPROVED"
            target_inc["approved_by"] = actor
            target_inc["approved_at"] = time.time()

        audit.record_audit_event("approved", incident_id=inc_id, actor=actor, details={"action": action})
        try:
            import mcp_server
            mcp_server.update_approval_status(inc_id, "approved", actor)
        except Exception:
            pass
        take_snapshot(inc_id, "infrastructure")

        if target_inc:
            target_inc["state"] = "APPLIED"

        audit.record_audit_event("applied", incident_id=inc_id, actor=actor, details={"action": action})
        t_fix_start = time.monotonic()
        res = core.apply_fix(action, diag, ev, use_mem)
        measured_dur = res.get("seconds_to_resolve")
        if measured_dur is None:
            elapsed_s = round(time.monotonic() - t_fix_start, 2)
            measured_dur = elapsed_s if elapsed_s >= 0.05 else None

        recovered = res.get("recovered", False)
        before_m = res.get("before", {})
        after_m = res.get("after", {})

        p95_before = (
            (target_inc.get("detection_snapshot") or {}).get("p95_ms")
            if target_inc
            else None
        ) or before_m.get("p95_ms") or 0
        p95_after = after_m.get("p95_ms") or 0
        errors_after = after_m.get("errors", 0)

        res["before"] = {"p95_ms": p95_before, "errors": before_m.get("errors", 0)}
        res["after"] = {"p95_ms": p95_after, "errors": errors_after}

        slo_val = 200 if getattr(core, "FAST_MODE", False) else policy.get_slo_p95_ms()
        healthy = (
            not res.get("regressed")
            and policy.is_service_healthy(after_m, before_m, slo_p95_ms=slo_val)
        )
        if not healthy:
            fail_reason = (
                res.get("failure_reason")
                or f"Verification failed: {errors_after} errors, p95 {p95_after}ms"
            )
            execute_rollback(
                inc_id,
                actor="system:auto_rollback",
                reason=fail_reason,
            )
            audit.record_audit_event(
                "verified",
                incident_id=inc_id,
                actor="system:verification",
                details={
                    "action": action,
                    "recovered": False,
                    "regressed": bool(res.get("regressed")),
                    "verified_twice": False,
                    "reason": fail_reason,
                    "duration_s": measured_dur,
                    "before": res["before"],
                    "after": res["after"],
                },
            )
            if target_inc:
                target_inc["state"] = "ROLLED_BACK"
                target_inc["status"] = "failed" if res.get("regressed") else "rolled_back"
                target_inc["failure_reason"] = fail_reason
                target_inc["fix_result"] = res
            res["recovered"] = False
            res["auto_rolled_back"] = True
            res["failure_reason"] = fail_reason
        elif recovered:
            proof = impact.compute_incident_proof(diag, use_memory=use_mem)
            res.update(proof)
            res.setdefault("verified_twice", True)
            audit.record_audit_event(
                "verified",
                incident_id=inc_id,
                actor="system:verification",
                details={
                    "action": action,
                    "recovered": True,
                    "verified_twice": bool(res.get("verified_twice", True)),
                    "duration_s": measured_dur,
                    "before": res["before"],
                    "after": res["after"],
                    "wrong_attempts_avoided": proof["wrong_attempts_avoided"],
                    "skipped_failed_actions": proof["skipped_failed_actions"],
                },
            )
            now = time.time()
            if target_inc:
                target_inc["state"] = "VERIFIED"
                target_inc["status"] = "VERIFIED"
                target_inc["resolved_at"] = now
                target_inc["fix_result"] = res
                svc = target_inc.get("service", "checkout")
                sig = target_inc.get("signature")
                if sig:
                    INCIDENT_COOLDOWNS[f"{svc}:{sig}"] = now
                INCIDENT_COOLDOWNS[svc] = now
            else:
                with watcher_lock:
                    for inc in INCIDENTS:
                        if inc.get("id") == inc_id or inc.get("status") == "detected":
                            inc["state"] = "VERIFIED"
                            inc["status"] = "VERIFIED"
                            inc["resolved_at"] = now
                            inc["fix_result"] = res

        return res


def apply_code_fix(proposal: dict, actor: str = "human:operator") -> dict:
    with approval_lock:
        inc_id = proposal.get("incident_id")
        target_inc = None
        with watcher_lock:
            if inc_id:
                for i in INCIDENTS:
                    if i.get("id") == inc_id:
                        target_inc = i
                        break
            if not target_inc:
                open_incs = [
                    i for i in INCIDENTS
                    if i.get("state") in ["OPEN", "APPROVED", "APPLIED"]
                    or i.get("status") in ["detected", "codefix_proposed", "OPEN"]
                ]
                if open_incs:
                    target_inc = open_incs[-1]
                    inc_id = target_inc.get("id")

        if not inc_id:
            inc_id = "inc-active"

        if target_inc:
            current_state = target_inc.get("state", "OPEN")
            if current_state != "OPEN":
                return {
                    "ok": False,
                    "status": "already_handled",
                    "message": f"Already handled: {current_state}",
                    "state": current_state,
                    "recovered": current_state == "VERIFIED",
                    "incident_id": inc_id,
                }
            target_inc["state"] = "APPROVED"
            target_inc["approved_by"] = actor
            target_inc["approved_at"] = time.time()

        audit.record_audit_event("approved", incident_id=inc_id, actor=actor, details={"type": "codefix"})
        try:
            import mcp_server
            mcp_server.update_approval_status(inc_id, "approved", actor)
        except Exception:
            pass
        take_snapshot(inc_id, "codefix")

        if target_inc:
            target_inc["state"] = "APPLIED"

        try:
            audit.record_audit_event("applied", incident_id=inc_id, actor=actor, details={"type": "codefix"})
            res = codefix.approve(proposal)

            recovered = bool(res.get("recovered"))
            pr_url = res.get("pr_url") or (res.get("git", {}).get("pr_url"))

            before_m = res.get("before", {})
            after_m = res.get("after", {})
            p95_before = (
                (target_inc.get("detection_snapshot") or {}).get("p95_ms")
                if target_inc
                else None
            ) or before_m.get("p95_ms") or 0
            p95_after = after_m.get("p95_ms") or res.get("metrics", {}).get("p95_ms", 0)
            errors_after = after_m.get("errors", 0) if "errors" in after_m else res.get("metrics", {}).get("errors", 0)

            res["before"] = {"p95_ms": p95_before, "errors": before_m.get("errors", 0)}
            res["after"] = {"p95_ms": p95_after, "errors": errors_after}

            audit.record_audit_event("verified", incident_id=inc_id, actor="system:verification", details=res)

            if not recovered:
                fail_reason = res.get("failure_reason") or "Codefix verification failed"
                execute_rollback(inc_id, actor="system:auto_rollback", reason=fail_reason)
                if target_inc:
                    target_inc["state"] = "ROLLED_BACK"
                    target_inc["status"] = "failed" if res.get("regressed") else "rolled_back"
                    target_inc["failure_reason"] = fail_reason
                res["auto_rolled_back"] = True
                res["failure_reason"] = fail_reason
            else:
                now = time.time()
                if target_inc:
                    target_inc["state"] = "VERIFIED"
                    target_inc["status"] = "VERIFIED"
                    target_inc["resolved_at"] = now
                    target_inc["codefix_result"] = res
                    if pr_url:
                        target_inc["pr_url"] = pr_url
                    svc = target_inc.get("service", "checkout")
                    sig = target_inc.get("signature")
                    if sig:
                        INCIDENT_COOLDOWNS[f"{svc}:{sig}"] = now
                    INCIDENT_COOLDOWNS[svc] = now

            with codefix_lock:
                CURRENT_CODEFIX["approved"] = True
                CURRENT_CODEFIX["result"] = res
                if pr_url:
                    CURRENT_CODEFIX["pr_url"] = pr_url
            with watcher_lock:
                for inc in INCIDENTS:
                    if inc.get("id") == inc_id or inc.get("status") in ["detected", "codefix_proposed"]:
                        inc["state"] = "VERIFIED" if recovered else "ROLLED_BACK"
                        inc["status"] = "VERIFIED" if recovered else "failed"
                        inc["resolved_at"] = time.time()
                        inc["codefix_result"] = res
                        if pr_url:
                            inc["pr_url"] = pr_url
            return res
        except Exception as e:
            execute_rollback(inc_id, actor="system:auto_rollback", reason=f"Exception during codefix: {e}")
            if target_inc:
                target_inc["state"] = "ROLLED_BACK"
                target_inc["status"] = "failed"
            raise e


def execute_approve_by_id(inc_id: str, actor: str = "human:operator") -> dict:
    inc = get_incident_by_id(inc_id)
    if inc and inc.get("state", "OPEN") != "OPEN":
        current_state = inc.get("state", "OPEN")
        return {
            "ok": False,
            "status": "already_handled",
            "message": f"Already handled: {current_state}",
            "state": current_state,
            "recovered": current_state == "VERIFIED",
            "incident_id": inc_id,
        }
    if inc and (inc.get("type") == "codefix" or inc.get("codefix_proposal")):
        prop = inc.get("codefix_proposal") or CURRENT_CODEFIX.get("proposal")
        if prop:
            appr_id = prop.get("approval_id") or inc.get("approval_id")
            if not appr_id and inc.get("state", "OPEN") == "OPEN":
                appr_id = approvals.issue_approval(inc_id, "codefix", evidence=prop, payload=approvals.codefix_payload(prop)).get("approval_id")
                prop["approval_id"] = appr_id
            if appr_id:
                ok_appr, reason_appr, _ = approvals.consume_approval(appr_id, action="codefix", incident_id=inc_id, payload=approvals.codefix_payload(prop))
                if not ok_appr:
                    audit.record_audit_event("fix_rejected", incident_id=inc_id, actor=actor, details={"action": "codefix", "approval_id": appr_id, "reason": reason_appr})
                    return {"ok": False, "status": "rejected", "reason": reason_appr, "incident_id": inc_id}
            return apply_code_fix(prop, actor=actor)
    elif CURRENT_CODEFIX.get("proposal") and CURRENT_CODEFIX["proposal"].get("incident_id") == inc_id:
        prop = CURRENT_CODEFIX["proposal"]
        appr_id = prop.get("approval_id")
        if not appr_id and (not inc or inc.get("state", "OPEN") == "OPEN"):
            appr_id = approvals.issue_approval(inc_id, "codefix", evidence=prop, payload=approvals.codefix_payload(prop)).get("approval_id")
            prop["approval_id"] = appr_id
        if appr_id:
            ok_appr, reason_appr, _ = approvals.consume_approval(appr_id, action="codefix", incident_id=inc_id, payload=approvals.codefix_payload(prop))
            if not ok_appr:
                audit.record_audit_event("fix_rejected", incident_id=inc_id, actor=actor, details={"action": "codefix", "approval_id": appr_id, "reason": reason_appr})
                return {"ok": False, "status": "rejected", "reason": reason_appr, "incident_id": inc_id}
        return apply_code_fix(prop, actor=actor)

    diag = (inc.get("diagnosis") if inc else {}) or {}
    ev = (inc.get("evidence") if inc else {}) or {}
    action = diag.get("action", "scale_pool")
    if action not in core.ALLOWED_ACTIONS:
        audit.record_audit_event("fix_rejected", incident_id=inc_id, actor=actor, details={"action": action, "reason": "Action not in ALLOWED_ACTIONS whitelist"})
        return {"ok": False, "status": "rejected", "reason": f"Disallowed action '{action}'", "incident_id": inc_id}

    appr_id = (inc.get("approval_id") if inc else None) or diag.get("approval_id")
    if not appr_id and inc and inc.get("state", "OPEN") == "OPEN":
        appr_id = approvals.issue_approval(inc_id, action, evidence=ev).get("approval_id")
        inc["approval_id"] = appr_id
    if appr_id:
        ok_appr, reason_appr, _ = approvals.consume_approval(appr_id, action=action, incident_id=inc_id)
        if not ok_appr:
            audit.record_audit_event("fix_rejected", incident_id=inc_id, actor=actor, details={"action": action, "approval_id": appr_id, "reason": reason_appr})
            return {"ok": False, "status": "rejected", "reason": reason_appr, "incident_id": inc_id}

    return apply_infra_fix(action, diag, ev, use_mem=True, actor=actor, inc_id=inc_id)


@app.post("/api/fix")
def fix(body: dict = Body(...)):
    action = body.get("action")
    diag = body.get("diagnosis", {})
    ev = body.get("evidence", {})
    use_mem = body.get("use_memory", True)
    actor = body.get("actor", "human:operator")
    inc_id = body.get("incident_id")
    approval_id = body.get("approval_id")

    # 1. Validate action against ALLOWED_ACTIONS whitelist BEFORE anything else
    if not isinstance(action, str) or action not in core.ALLOWED_ACTIONS:
        audit.record_audit_event(
            "fix_rejected",
            incident_id=inc_id,
            actor=actor,
            details={"action": action, "approval_id": approval_id, "reason": f"Unknown or disallowed action '{action}'"},
        )
        raise HTTPException(400, f"Unknown or disallowed action: {action}")

    # 2. Require and atomically consume a valid, unexpired, unused, matching approval_id
    ok_appr, reason_appr, rec = approvals.consume_approval(
        approval_id,
        action=action,
        incident_id=inc_id,
    )
    if not ok_appr:
        audit.record_audit_event(
            "fix_rejected",
            incident_id=inc_id or (rec or {}).get("incident_id"),
            actor=actor,
            details={"action": action, "approval_id": approval_id, "reason": reason_appr},
        )
        raise HTTPException(403, f"Fix rejected: {reason_appr}")

    resolved_inc_id = inc_id or (rec or {}).get("incident_id")
    try:
        return apply_infra_fix(action, diag, ev, use_mem=use_mem, actor=actor, inc_id=resolved_inc_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(502, f"Fix failed: {e}")


@app.get("/api/incidents")
def list_incidents():
    return INCIDENTS


@app.get("/api/memory")
def get_memory():
    return memory.load()


@app.delete("/api/memory")
def clear_memory():
    memory.clear()
    return {"ok": True}


@app.post("/api/admin/reset-demo-data")
def reset_demo_data():
    """
    Clears audit, memory, incidents, and ingested logs (not benchmark results).
    """
    data_dir = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))

    # 1. Clear memory (and restore seeded state when DEMO_MODE=true)
    memory.clear()
    if is_demo_mode():
        memory.seed_memory(force=True)

    # 2. Clear audit log
    audit_log = os.path.join(data_dir, "audit.log")
    if os.path.exists(audit_log):
        try:
            os.remove(audit_log)
        except Exception:
            pass

    # 3. Clear ingested logs
    ingested_logs = os.path.join(data_dir, "ingested_logs.jsonl")
    if os.path.exists(ingested_logs):
        try:
            os.remove(ingested_logs)
        except Exception:
            pass

    # 4. Clear incident reports
    reports_dir = os.path.join(data_dir, "incident_reports")
    if os.path.exists(reports_dir):
        try:
            shutil.rmtree(reports_dir)
        except Exception:
            pass

    # 4b. Clear approval queue, issued approvals, and research cache
    for fname in ("approval_queue.json", "approvals.json", "research_cache.json"):
        fpath = os.path.join(data_dir, fname)
        if os.path.exists(fpath):
            try:
                os.remove(fpath)
            except Exception:
                pass

    # 5. Clear runtime incidents, snapshots, codefix, cooldowns
    with watcher_lock:
        INCIDENTS.clear()
        INCIDENT_COOLDOWNS.clear()
    with snapshot_lock:
        SNAPSHOTS.clear()
    with codefix_lock:
        CURRENT_CODEFIX["proposal"] = None
        CURRENT_CODEFIX["approved"] = False
        CURRENT_CODEFIX["result"] = None
        CURRENT_CODEFIX["incident_id"] = None

    return {"status": "ok", "message": "Demo data reset successfully"}


@app.post("/api/admin/memory/seed")
def reset_memory_to_trained():
    """Load seeded incident memory (used for DEMO_MODE 'Reset to trained')."""
    entries = memory.seed_memory(force=True)
    return {"status": "ok", "mode": "trained", "memory_count": len(entries)}


@app.post("/api/admin/memory/empty")
def reset_memory_to_untrained():
    """Empty incident memory (used for DEMO_MODE 'Reset to untrained')."""
    memory.clear()
    return {"status": "ok", "mode": "untrained", "memory_count": 0}


# Benchmark endpoints
@app.get("/api/benchmark")
def get_benchmark():
    res_path = os.path.join(ROOT_DIR, "benchmark", "results.json")
    if os.path.exists(res_path):
        try:
            with open(res_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            raise HTTPException(500, f"Error reading benchmark results: {e}")
    return {}


@app.post("/api/benchmark/run")
def start_benchmark(body: dict = Body(default={})):
    rounds = body.get("rounds", 3)
    seeds = body.get("seeds")
    seed = body.get("seed", 42)
    if seeds is None and "seed" not in body:
        seeds = [1, 2, 3, 4, 5]
    total_tasks = (len(seeds) if seeds else 1) * rounds * 6 * 2
    with benchmark_lock:
        if BENCHMARK_STATUS["running"]:
            return {"status": "already_running", "benchmark": BENCHMARK_STATUS}
        BENCHMARK_STATUS.update({
            "running": True,
            "completed": 0,
            "total": total_tasks,
            "percent": 0.0,
            "arm": None,
            "fault": None,
            "round": None,
            "error": None,
        })
    t = threading.Thread(target=_run_benchmark_task, args=(rounds, seed, seeds), daemon=True)
    t.start()
    return {"status": "started", "rounds": rounds, "seed": seed, "seeds": seeds}


@app.get("/api/benchmark/status")
def get_benchmark_status():
    with benchmark_lock:
        return dict(BENCHMARK_STATUS)


@app.get("/api/business-impact")
def get_business_impact_rates():
    """Return reduction rates read from benchmark/results.json, or disabled status if missing."""
    data = impact.load_benchmark_results()
    rates = impact.extract_reduction_rates(data) if data is not None else None
    if not rates:
        return {
            "enabled": False,
            "error": "benchmark/results.json is missing or incomplete. Run the benchmark first to measure reduction rates.",
        }
    return {
        "enabled": True,
        "rates": rates,
        "source_text": rates["source_text"],
    }


@app.post("/api/business-impact/calculate")
def calculate_business_impact_endpoint(body: dict = Body(...)):
    """Calculate business impact outputs from user inputs and benchmark/results.json rates."""
    return impact.calculate_business_impact(
        incidents_per_month=body.get("incidents_per_month", 0),
        avg_minutes_to_resolve=body.get("avg_minutes_to_resolve", 0),
        downtime_cost_per_minute=body.get("downtime_cost_per_minute", 0),
        currency=body.get("currency", "USD"),
        oncall_engineers=body.get("oncall_engineers", 1),
    )


# Code-fix endpoints
@app.post("/api/codefix/propose")
def propose_codefix(body: dict = Body(default={})):
    incident_id = body.get("incident_id")
    target_inc = None
    with watcher_lock:
        if incident_id:
            for inc in INCIDENTS:
                if inc.get("id") == incident_id:
                    target_inc = inc
                    break
        if not target_inc:
            open_incs = [
                i for i in INCIDENTS
                if i.get("state") in ["OPEN", "APPROVED", "APPLIED"]
                or i.get("status") in ["detected", "codefix_proposed", "OPEN"]
            ]
            if open_incs:
                target_inc = open_incs[-1]
                incident_id = target_inc.get("id")

    svc = target_inc.get("service", "checkout") if target_inc else "checkout"
    resolved_inc_id = incident_id or f"inc-{uuid.uuid4().hex[:6]}"
    proposal = codefix.propose(incident_id=resolved_inc_id, service=svc)
    if "error" in proposal:
        raise HTTPException(400, proposal["error"])
    proposal["incident_id"] = resolved_inc_id

    appr = approvals.issue_approval(
        resolved_inc_id,
        "codefix",
        evidence=proposal.get("traceback_info") or proposal,
        payload=approvals.codefix_payload(proposal),
    )
    proposal["approval_id"] = appr["approval_id"]

    with codefix_lock:
        CURRENT_CODEFIX["proposal"] = proposal
        CURRENT_CODEFIX["approved"] = False
        CURRENT_CODEFIX["result"] = None
        CURRENT_CODEFIX["incident_id"] = resolved_inc_id

    # Evaluate policy for codefix
    pol = policy.evaluate_policy(
        action="codefix",
        confidence=0.90,
        is_codefix=True,
    )
    proposal["policy_decision"] = pol

    if target_inc:
        target_inc["codefix_proposal"] = proposal
        target_inc["policy_decision"] = pol
        target_inc["approval_id"] = appr["approval_id"]
        if not target_inc.get("notified") and pol.get("decision") == "NEEDS_APPROVAL":
            target_inc["notified"] = True
            telegram_bot.notify_needs_approval(target_inc)
    elif pol.get("decision") == "NEEDS_APPROVAL":
        telegram_bot.notify_needs_approval({
            "id": resolved_inc_id,
            "service": "checkout",
            "source": "auto_detected",
            "title": proposal.get("summary") or "Automated Code Fix Proposed",
            "type": "codefix",
            "codefix_proposal": proposal,
            "policy_decision": pol,
        })

    return proposal


@app.post("/api/codefix/approve")
def approve_codefix(body: dict = Body(default={})):
    # Only the server-held proposal can be applied. A caller-supplied proposal is never trusted.
    stored = CURRENT_CODEFIX.get("proposal")
    inc_hint = body.get("incident_id") or (stored or {}).get("incident_id")
    if inc_hint:
        with watcher_lock:
            for i in INCIDENTS:
                if i.get("id") == inc_hint and i.get("codefix_proposal"):
                    stored = i["codefix_proposal"]
                    break
    if not stored:
        raise HTTPException(400, "No active codefix proposal to approve.")
    supplied = body.get("proposal")
    if supplied and approvals.codefix_payload(supplied) != approvals.codefix_payload(stored):
        audit.record_audit_event(
            "fix_rejected",
            incident_id=stored.get("incident_id"),
            actor=body.get("actor", "human:operator"),
            details={"action": "codefix", "reason": "Supplied proposal differs from the one that was proposed"},
        )
        raise HTTPException(403, "Code fix rejected: supplied proposal differs from the one that was proposed")
    proposal = stored

    actor = body.get("actor", "human:operator")
    approval_id = body.get("approval_id") or proposal.get("approval_id")
    inc_id = body.get("incident_id") or proposal.get("incident_id")

    ok_appr, reason_appr, rec = approvals.consume_approval(
        approval_id,
        action="codefix",
        incident_id=inc_id,
        payload=approvals.codefix_payload(proposal),
    )
    if not ok_appr:
        audit.record_audit_event(
            "fix_rejected",
            incident_id=inc_id or (rec or {}).get("incident_id"),
            actor=actor,
            details={"action": "codefix", "approval_id": approval_id, "reason": reason_appr},
        )
        raise HTTPException(403, f"Code fix rejected: {reason_appr}")

    try:
        return apply_code_fix(proposal, actor=actor)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Code fix application failed: {e}")


@app.get("/api/integrations")
def get_integrations():
    """Return status chips for GitHub, Telegram, n8n, and Olostep without exposing secrets."""
    gh_token = os.environ.get("GITHUB_TOKEN")
    tg_configured = telegram_bot.is_configured()
    n8n_configured = n8n.is_configured()
    olostep_configured = research.is_configured()

    return {
        "github": {
            "configured": bool(gh_token),
            "status": "Configured (token active)" if gh_token else "Not configured",
            "feature": "Pull Request creation & branch pushing",
        },
        "telegram": {
            "configured": tg_configured,
            "status": "Configured (polling active)" if tg_configured else "Not configured",
            "feature": "Interactive 2-way approval via Telegram bot",
        },
        "n8n": {
            "configured": n8n_configured,
            "status": "Configured (HMAC signed webhook)" if n8n_configured else "Not configured",
            "feature": "Outbound webhook dispatch for workflow automation",
        },
        "olostep": {
            "configured": olostep_configured,
            "status": "Configured (API key active)" if olostep_configured else "Not configured",
            "feature": "Incident web research & troubleshooting citations via Olostep",
        },
    }


@app.get("/api/codefix/status")
def get_codefix_status():
    with codefix_lock:
        return dict(CURRENT_CODEFIX)


@app.post("/api/bug/inject")
def inject_bug_endpoint(name: str):
    try:
        return core.break_bug(name)
    except Exception as e:
        raise HTTPException(502, f"Failed to inject bug: {e}")


@app.post("/api/bug/restore")
def restore_bug_endpoint():
    try:
        core.restore_bug()
        return {"ok": True}
    except Exception as e:
        raise HTTPException(502, f"Failed to restore bug: {e}")


# ==============================================================================
# SINGLE-PORT PRODUCTION STATIC DASHBOARD & SPA FALLBACK
# ==============================================================================

def _serve_dashboard_path(full_path: str = ""):
    if full_path == "api" or full_path.startswith("api/") or full_path == "v1" or full_path.startswith("v1/"):
        raise HTTPException(404, "Not found")

    dist_root = os.path.abspath(DASHBOARD_DIST)
    index_file = os.path.join(dist_root, "index.html")
    if not os.path.isfile(index_file):
        raise HTTPException(404, "Dashboard build not found (run npm run build in dashboard/)")

    rel = full_path.lstrip("/")
    if rel:
        candidate = os.path.abspath(os.path.join(dist_root, rel))
        if (candidate == dist_root or candidate.startswith(dist_root + os.sep)) and os.path.isfile(candidate):
            return FileResponse(candidate)

    return FileResponse(index_file)


@app.get("/", include_in_schema=False)
def serve_dashboard_root():
    return _serve_dashboard_path("")


@app.get("/{full_path:path}", include_in_schema=False)
def serve_dashboard_spa(full_path: str):
    return _serve_dashboard_path(full_path)
