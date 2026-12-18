import json, time, threading, urllib.request, os
from memory import remember, signature, context as memory_context
import policy

BASE = "http://127.0.0.1:8000"
INCIDENT = {"started": None, "wrong_attempts": 0}
FAST_MODE = False
SUSTAINED_VERIFY_DELAY_S = 3.0
FAST_SUSTAINED_VERIFY_DELAY_S = 0.05

ALLOWED_ACTIONS = {
    "rollback_config",
    "scale_pool",
    "restart_service",
    "add_index",
    "rollback_deploy",
    "enable_circuit_breaker",
    "enable_cache",
    "free_disk_space",
    "rotate_certificate",
    "enable_request_backoff",
}


def set_fast_mode(enabled: bool):
    global FAST_MODE
    FAST_MODE = enabled
    try:
        _req(f"/fast_mode?enabled={'true' if enabled else 'false'}", "POST")
    except Exception:
        pass


def _req(path, method="GET", timeout=25):
    req = urllib.request.Request(BASE + path, method=method)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read() or b"{}")


def status():
    return _req("/metrics", timeout=2)


def _one(results, lock):
    t = time.time()
    try:
        urllib.request.urlopen(urllib.request.Request(BASE + "/checkout", method="POST"), timeout=15)
        ok = True
    except Exception:
        ok = False
    with lock:
        results.append((ok, round((time.time() - t) * 1000)))


def burst(n=20):
    results, lock = [], threading.Lock()
    ts = [threading.Thread(target=_one, args=(results, lock)) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    lat = sorted(ms for ok, ms in results if ok)
    p95 = lat[max(int(len(lat) * 0.95) - 1, 0)] if lat else None
    return {"requests": n, "errors": sum(1 for ok, _ in results if not ok), "p95_ms": p95}


def break_service(fault="pool_exhaustion", burst_n=None):
    _req("/reset", "POST")  # start every incident from a clean, reproducible state
    if fault == "pool":
        fault = "pool_exhaustion"

    # Support code bug variants as break targets
    code_bugs = {"discount_null", "off_by_one", "key_error"}
    if fault.startswith("bug:"):
        bug_name = fault[4:]
        _req(f"/bug/inject?name={bug_name}", "POST")
    elif fault in code_bugs:
        _req(f"/bug/inject?name={fault}", "POST")
    else:
        _req(f"/fault/{fault}?on=true", "POST")

    INCIDENT["started"] = time.time()
    INCIDENT["wrong_attempts"] = 0
    n = burst_n if burst_n is not None else (10 if FAST_MODE else 20)
    return burst(n)


def break_bug(name="discount_null", burst_n=None):
    _req("/reset", "POST")
    _req(f"/bug/inject?name={name}", "POST")
    INCIDENT["started"] = time.time()
    INCIDENT["wrong_attempts"] = 0
    n = burst_n if burst_n is not None else (10 if FAST_MODE else 20)
    return burst(n)


def restore_bug():
    _req("/bug/restore", "POST")


def reset():
    _req("/reset", "POST")
    INCIDENT["started"] = None
    INCIDENT["wrong_attempts"] = 0


def verify_sustained_recovery(before=None, burst_n=None, slo_p95_ms=None, delay_s=None):
    """
    Verify recovery using two health bursts separated by ~3 seconds (shorter in FAST_MODE).
    Recovery succeeds ONLY if both bursts pass the absolute SLO check.
    """
    n = burst_n if burst_n is not None else (8 if FAST_MODE else 10)
    slo = slo_p95_ms if slo_p95_ms is not None else (200 if FAST_MODE else policy.get_slo_p95_ms())
    wait_s = delay_s if delay_s is not None else (FAST_SUSTAINED_VERIFY_DELAY_S if FAST_MODE else SUSTAINED_VERIFY_DELAY_S)

    after_first = burst(n)
    first_passed = policy.is_service_healthy(after_first, before, slo_p95_ms=slo)
    if (not first_passed and after_first.get("errors", 0) == 0
            and after_first.get("p95_ms") is not None):
        # Latency-only miss (0 errors): likely a cold-start/scheduling spike right after
        # the fix. Re-measure once before declaring failure so a transient blip is not
        # recorded as a failed fix in memory.
        time.sleep(0.5 if FAST_MODE else 1.5)
        after_first = burst(n)
        first_passed = policy.is_service_healthy(after_first, before, slo_p95_ms=slo)
    if not first_passed:
        return {
            "recovered": False,
            "after": after_first,
            "verified_twice": False,
            "regressed": False,
            "failure_reason": None,
            "verification_bursts": [after_first],
        }

    if wait_s and wait_s > 0:
        time.sleep(wait_s)

    after_second = burst(n)
    second_passed = policy.is_service_healthy(after_second, before, slo_p95_ms=slo)
    if second_passed:
        return {
            "recovered": True,
            "after": after_second,
            "verified_twice": True,
            "regressed": False,
            "failure_reason": None,
            "verification_bursts": [after_first, after_second],
        }

    return {
        "recovered": False,
        "after": after_second,
        "verified_twice": False,
        "regressed": True,
        "failure_reason": "regressed after initial pass",
        "verification_bursts": [after_first, after_second],
    }


def apply_fix(action, diagnosis, evidence, use_memory, memory_path=None, burst_n=None):
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        raise ValueError(f"Action '{action}' is not in the allowed ACTIONS whitelist")

    before = status()
    _req(f"/fix/{action}", "POST")
    verification = verify_sustained_recovery(before=before, burst_n=burst_n)
    after = verification["after"]
    recovered = verification["recovered"]
    secs = round(time.time() - INCIDENT["started"], 2) if INCIDENT["started"] else None

    if not recovered:
        INCIDENT["wrong_attempts"] += 1
    wrong_attempts = INCIDENT["wrong_attempts"]

    result = {
        "action": action,
        "before": {"p95_ms": before.get("p95_ms", 0), "errors": before.get("errors", 0)},
        "after": after,
        "recovered": recovered,
        "verified_twice": verification["verified_twice"],
        "regressed": verification["regressed"],
        "failure_reason": verification["failure_reason"],
        "verification_bursts": verification["verification_bursts"],
        "seconds_to_resolve": secs,
        "wrong_attempts": wrong_attempts,
        "memory_on": use_memory,
    }
    remember({
        "signature": signature(evidence),
        "root_cause": diagnosis.get("root_cause"),
        "action": action,
        "worked": recovered,
        "before": result["before"],
        "after": after,
        "seconds_to_resolve": secs,
        "wrong_attempts": wrong_attempts,
        "memory_on": use_memory,
        "context": memory_context(evidence),
    }, path=memory_path)
    return result
