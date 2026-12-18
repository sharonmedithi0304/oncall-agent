import os, sys, time, threading, urllib.request, json
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "agent")))

from demo_app.main import app as demo_app
import core, collect, diagnose, policy, validator

NEW_FAULTS = [
    # fault, right fix, wrong fix, error-class keyword, expected root-cause keyword
    ("disk_full", "free_disk_space", "restart_service", "disk full", "Disk full"),
    ("cert_expired", "rotate_certificate", "restart_service", "certificate", "TLS certificate"),
    ("rate_limited", "enable_request_backoff", "restart_service", "rate limit", "rate limiting"),
]

# Orders produced by shuffled_fault_orders BEFORE the new faults existed (seeds 0, 1, 7).
# Adding fault types must never change the published benchmark shuffles.
FROZEN_ORIGINAL_ORDERS = json.loads('{"0": {"bad_deploy": ["rollback_deploy", "rollback_config", "restart_service"], "cache_disabled": ["enable_cache", "scale_pool", "restart_service"], "default": ["restart_service", "scale_pool", "rollback_config"], "downstream_timeout": ["restart_service", "enable_circuit_breaker", "scale_pool"], "memory_leak": ["scale_pool", "restart_service", "rollback_config"], "pool_exhaustion": ["restart_service", "scale_pool", "rollback_config"], "slow_query": ["scale_pool", "restart_service", "add_index"]}, "1": {"bad_deploy": ["restart_service", "rollback_config", "rollback_deploy"], "cache_disabled": ["enable_cache", "restart_service", "scale_pool"], "default": ["restart_service", "rollback_config", "scale_pool"], "downstream_timeout": ["restart_service", "enable_circuit_breaker", "scale_pool"], "memory_leak": ["rollback_config", "restart_service", "scale_pool"], "pool_exhaustion": ["rollback_config", "scale_pool", "restart_service"], "slow_query": ["restart_service", "add_index", "scale_pool"]}, "7": {"bad_deploy": ["rollback_config", "rollback_deploy", "restart_service"], "cache_disabled": ["enable_cache", "restart_service", "scale_pool"], "default": ["scale_pool", "rollback_config", "restart_service"], "downstream_timeout": ["enable_circuit_breaker", "restart_service", "scale_pool"], "memory_leak": ["rollback_config", "scale_pool", "restart_service"], "pool_exhaustion": ["restart_service", "rollback_config", "scale_pool"], "slow_query": ["restart_service", "add_index", "scale_pool"]}}')


@pytest.fixture(scope="module", autouse=True)
def ensure_server():
    running = False
    try:
        res = urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1)
        running = res.status == 200
    except Exception:
        pass
    if not running:
        import uvicorn
        server = uvicorn.Server(uvicorn.Config(demo_app, host="127.0.0.1", port=8000, log_level="warning"))
        threading.Thread(target=server.run, daemon=True).start()
        for _ in range(40):
            try:
                if urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1).status == 200:
                    break
            except Exception:
                time.sleep(0.1)
    core.reset()
    yield
    core.reset()


@pytest.mark.parametrize("fault,right_fix,wrong_fix,err_kw,root_kw", NEW_FAULTS)
def test_new_fault_end_to_end(fault, right_fix, wrong_fix, err_kw, root_kw):
    core.reset()
    core.break_service(fault)
    ev = collect.collect()
    assert ev["incident_detected"]
    assert err_kw in ev["error_class"]

    # The offline diagnosis names the right cause and its first guess is a plausible wrong one
    d = diagnose.heuristic(ev, [])
    assert root_kw in d["root_cause"]
    assert d["action"] == wrong_fix

    # The wrong fix does not recover; the right fix does and verifies twice
    wrong = core.apply_fix(wrong_fix, {"root_cause": fault}, ev, use_memory=False)
    assert not wrong["recovered"]
    right = core.apply_fix(right_fix, {"root_cause": fault}, ev, use_memory=False)
    assert right["recovered"] and right["verified_twice"]
    core.reset()


@pytest.mark.parametrize("fault,right_fix,wrong_fix,err_kw,root_kw", NEW_FAULTS)
def test_memory_skips_known_bad_fix_for_new_faults(fault, right_fix, wrong_fix, err_kw, root_kw, tmp_path):
    core.reset()
    core.break_service(fault)
    ev = collect.collect()
    mem = str(tmp_path / "mem.json")
    core.apply_fix(wrong_fix, {"root_cause": fault}, ev, use_memory=True, memory_path=mem)
    import memory
    past = memory.recall(ev, path=mem)
    d = diagnose.heuristic(ev, past)
    assert d["action"] != wrong_fix
    core.reset()


@pytest.mark.parametrize("action", ["free_disk_space", "rotate_certificate", "enable_request_backoff"])
def test_new_actions_are_whitelisted_and_need_approval(action):
    assert action in core.ALLOWED_ACTIONS
    assert action in validator.ALLOWED_ACTIONS and action in validator.REMEDIATION_ACTIONS
    decision = policy.evaluate_policy(action=action, confidence=0.99, memory_matches=[{"action": action, "worked": True}])
    assert decision["decision"] == "NEEDS_APPROVAL"


def test_original_benchmark_shuffles_are_unchanged():
    for seed in (0, 1, 7):
        got = diagnose.shuffled_fault_orders(seed)
        for key, order in FROZEN_ORIGINAL_ORDERS[str(seed)].items():
            assert got[key] == order, f"seed {seed} key {key} changed"
        for extra in diagnose.EXTRA_FAULT_KEYS:
            assert sorted(got[extra]) == sorted(diagnose.DEFAULT_FAULT_ORDERS[extra])
