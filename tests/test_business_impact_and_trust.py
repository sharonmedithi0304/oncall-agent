import json
import os
import re
import sys
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent import api
audit = api.audit
impact = api.impact
memory = api.memory
dg = api.dg


def _fixture_benchmark():
    return {
        "timestamp": 1795887500.0,
        "rounds": 3,
        "seed": 42,
        "summary": {
            "memory_off": {
                "first_try_success_rate": 0.167,
                "avg_wrong_attempts": 2.0,
                "avg_seconds_to_recovery": 4.0,
                "total_incidents": 18,
            },
            "memory_on": {
                "first_try_success_rate": 0.833,
                "avg_wrong_attempts": 0.5,
                "avg_seconds_to_recovery": 1.0,
                "total_incidents": 18,
            },
        },
    }


def test_calculator_math_against_fixture_results(tmp_path, monkeypatch):
    fixture_path = tmp_path / "results.json"
    fixture_path.write_text(json.dumps(_fixture_benchmark()), encoding="utf-8")

    res = impact.calculate_business_impact(
        incidents_per_month=20,
        avg_minutes_to_resolve=40,
        downtime_cost_per_minute=100,
        currency="INR",
        oncall_engineers=4,
        results_path=str(fixture_path),
    )

    assert res["enabled"] is True
    assert res["inputs"]["currency"] == "INR"
    assert res["rates"]["time_to_fix_reduction_rate"] == pytest.approx(0.75)
    assert res["rates"]["wrong_attempts_avoided_per_incident"] == pytest.approx(1.5)
    assert res["source_text"] == (
        "Based on our benchmark: 3 rounds, seed 42, memory the only difference. Your results will vary."
    )

    out = res["outputs"]
    # 20 * 40 * 0.75 = 600 min saved/mo
    assert out["downtime_minutes_before_per_month"] == pytest.approx(800.0)
    assert out["downtime_minutes_after_per_month"] == pytest.approx(200.0)
    assert out["minutes_saved_per_month"] == pytest.approx(600.0)
    # 600 * 100 = 60,000 / mo; * 12 = 720,000 / yr
    assert out["cost_saved_per_month"] == pytest.approx(60000.0)
    assert out["cost_saved_per_year"] == pytest.approx(720000.0)
    # 20 * (2.0 - 0.5) = 30 wrong actions avoided/mo
    assert out["wrong_actions_avoided_per_month"] == pytest.approx(30.0)
    assert out["engineer_hours_saved_per_month"] == pytest.approx(10.0)
    assert out["hours_saved_per_engineer_per_month"] == pytest.approx(2.5)

    # Also verify API endpoints read from results.json without hardcoding
    monkeypatch.setattr(impact, "DEFAULT_RESULTS_PATH", str(fixture_path))
    client = TestClient(api.app)
    r_rates = client.get("/api/business-impact")
    assert r_rates.status_code == 200
    assert r_rates.json()["enabled"] is True
    assert r_rates.json()["rates"]["time_to_fix_reduction_rate"] == pytest.approx(0.75)

    r_calc = client.post(
        "/api/business-impact/calculate",
        json={
            "incidents_per_month": 20,
            "avg_minutes_to_resolve": 40,
            "downtime_cost_per_minute": 100,
            "currency": "USD",
            "oncall_engineers": 4,
        },
    )
    assert r_calc.status_code == 200
    assert r_calc.json()["outputs"]["cost_saved_per_year"] == pytest.approx(720000.0)


def test_calculator_disabled_when_results_json_missing(tmp_path, monkeypatch):
    missing_path = str(tmp_path / "does_not_exist.json")
    res = impact.calculate_business_impact(
        incidents_per_month=20,
        avg_minutes_to_resolve=40,
        downtime_cost_per_minute=100,
        results_path=missing_path,
    )
    assert res["enabled"] is False
    assert "missing" in res["error"].lower()

    monkeypatch.setattr(impact, "DEFAULT_RESULTS_PATH", missing_path)
    client = TestClient(api.app)
    r_get = client.get("/api/business-impact")
    assert r_get.status_code == 200
    assert r_get.json()["enabled"] is False

    r_post = client.post(
        "/api/business-impact/calculate",
        json={"incidents_per_month": 10, "avg_minutes_to_resolve": 30, "downtime_cost_per_minute": 50},
    )
    assert r_post.status_code == 200
    assert r_post.json()["enabled"] is False


def test_calculator_savings_scale_linearly_with_inputs(tmp_path):
    fixture_path = tmp_path / "results.json"
    fixture_path.write_text(json.dumps(_fixture_benchmark()), encoding="utf-8")

    base = impact.calculate_business_impact(
        incidents_per_month=10,
        avg_minutes_to_resolve=30,
        downtime_cost_per_minute=200,
        currency="USD",
        oncall_engineers=2,
        results_path=str(fixture_path),
    )["outputs"]

    # 3x incidents -> 3x all savings
    scaled_inc = impact.calculate_business_impact(
        incidents_per_month=30,
        avg_minutes_to_resolve=30,
        downtime_cost_per_minute=200,
        currency="USD",
        oncall_engineers=2,
        results_path=str(fixture_path),
    )["outputs"]
    assert scaled_inc["minutes_saved_per_month"] == pytest.approx(base["minutes_saved_per_month"] * 3)
    assert scaled_inc["cost_saved_per_month"] == pytest.approx(base["cost_saved_per_month"] * 3)
    assert scaled_inc["cost_saved_per_year"] == pytest.approx(base["cost_saved_per_year"] * 3)
    assert scaled_inc["wrong_actions_avoided_per_month"] == pytest.approx(
        base["wrong_actions_avoided_per_month"] * 3
    )

    # 2x resolution minutes -> 2x downtime and cost savings
    scaled_mins = impact.calculate_business_impact(
        incidents_per_month=10,
        avg_minutes_to_resolve=60,
        downtime_cost_per_minute=200,
        currency="USD",
        oncall_engineers=2,
        results_path=str(fixture_path),
    )["outputs"]
    assert scaled_mins["minutes_saved_per_month"] == pytest.approx(base["minutes_saved_per_month"] * 2)
    assert scaled_mins["cost_saved_per_month"] == pytest.approx(base["cost_saved_per_month"] * 2)
    assert scaled_mins["cost_saved_per_year"] == pytest.approx(base["cost_saved_per_year"] * 2)

    # 2.5x cost/min -> 2.5x cost savings
    scaled_cost = impact.calculate_business_impact(
        incidents_per_month=10,
        avg_minutes_to_resolve=30,
        downtime_cost_per_minute=500,
        currency="USD",
        oncall_engineers=2,
        results_path=str(fixture_path),
    )["outputs"]
    assert scaled_cost["cost_saved_per_month"] == pytest.approx(base["cost_saved_per_month"] * 2.5)
    assert scaled_cost["cost_saved_per_year"] == pytest.approx(base["cost_saved_per_year"] * 2.5)


def test_tamper_test_detects_change_and_leaves_real_log_byte_identical():
    real_log = audit.get_default_audit_log()
    audit.record_audit_event("detected", incident_id="inc-t1", actor="system:watcher", details={"p95_ms": 1200})
    audit.record_audit_event("diagnosed", incident_id="inc-t1", actor="agent:diagnose", details={"action": "rollback_config"})
    audit.record_audit_event("applied", incident_id="inc-t1", actor="human:operator", details={"action": "rollback_config"})
    audit.record_audit_event("verified", incident_id="inc-t1", actor="system:verification", details={"recovered": True})

    with open(real_log, "rb") as f:
        before_bytes = f.read()

    client = TestClient(api.app)
    res = client.post("/api/audit/tamper-test")
    assert res.status_code == 200
    body = res.json()

    assert body["tamper_detected"] is True
    assert body["verified"] is False
    assert body["tampered_index"] == 1
    assert body["total_entries"] == 4
    assert body["stored_hash"]
    assert body["computed_hash"]
    assert body["stored_hash"] != body["computed_hash"]
    assert body["real_log_verified"] is True
    assert body["real_log_total_entries"] == 4

    with open(real_log, "rb") as f:
        after_bytes = f.read()

    assert after_bytes == before_bytes, "Real audit log must remain byte-identical after tamper test"

    # Verify real chain endpoint confirms untouched green status
    v_res = client.get("/api/audit/verify")
    assert v_res.status_code == 200
    assert v_res.json()["verified"] is True
    assert v_res.json()["total_entries"] == 4


def test_tamper_test_on_empty_log_does_not_create_real_log():
    real_log = audit.get_default_audit_log()
    assert not os.path.exists(real_log)

    res = audit.run_tamper_test()
    assert res["tamper_detected"] is True
    assert res["verified"] is False
    assert res["used_sample_copy"] is True
    assert res["stored_hash"] != res["computed_hash"]
    assert not os.path.exists(real_log), "Tamper test must not create or write to the real audit log"


def test_skipped_attempts_count_for_seeded_recall(monkeypatch):
    memory.seed_memory(force=True)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)

    pool_ev = {
        "incident_detected": True,
        "error_count": 9,
        "error_class": "QueuePool limit reached, connection timed out",
        "top_errors": [["QueuePool limit reached, connection timed out", 9]],
        "symptom_type": "errors",
        "version_changed": False,
        "last_config_change": {"msg": "config changed", "pool_hold_s": 2},
        "p95_before_ms": 24,
        "p95_after_ms": 1850,
    }
    monkeypatch.setattr(dg, "collect", lambda: pool_ev)

    _, d_on = dg.diagnose(use_memory=True, force_offline=True)
    assert d_on["action"] == "rollback_config"
    assert d_on["wrong_attempts_avoided"] == 2
    assert set(d_on["skipped_failed_actions"]) == {"scale_pool", "restart_service"}

    _, d_off = dg.diagnose(use_memory=False, force_offline=True)
    assert d_off["action"] == "scale_pool"
    assert d_off["wrong_attempts_avoided"] == 0
    assert d_off["skipped_failed_actions"] == []

    # Without failed durations in audit log -> count only, no outage minutes
    proof_no_audit = impact.compute_incident_proof(d_on, use_memory=True)
    assert proof_no_audit["wrong_attempts_avoided"] == 2
    assert proof_no_audit["avoided_outage_minutes"] is None
    assert proof_no_audit["measured_from_run"] is True

    # With a measured failed attempt in the audit log -> also reports outage avoided
    audit.record_audit_event("applied", incident_id="inc-prev", actor="human:operator", details={"action": "scale_pool"})
    audit.record_audit_event(
        "verified",
        incident_id="inc-prev",
        actor="system:verification",
        details={"action": "scale_pool", "recovered": False, "duration_s": 90.0},
    )
    proof_with_audit = impact.compute_incident_proof(d_on, use_memory=True)
    assert proof_with_audit["wrong_attempts_avoided"] == 2
    assert proof_with_audit["avoided_outage_minutes"] == pytest.approx(1.5)
    assert proof_with_audit["measured_from_run"] is True

    # Verify /api/fix attaches wrong_attempts_avoided when recovered (via valid approval_id)
    monkeypatch.setattr(
        api.core,
        "apply_fix",
        lambda action, diag, ev, use_mem: {
            "action": action,
            "before": {"p95_ms": 1850, "errors": 9},
            "after": {"p95_ms": 20, "errors": 0},
            "recovered": True,
            "verified_twice": True,
            "seconds_to_resolve": 0.9,
            "wrong_attempts": 0,
            "memory_on": use_mem,
        },
    )
    client = TestClient(api.app)
    diag_resp = client.post("/api/diagnose?use_memory=true&force_offline=true")
    assert diag_resp.status_code == 200
    diag_payload = diag_resp.json()

    fix_res = client.post(
        "/api/fix",
        json={
            "action": "rollback_config",
            "diagnosis": diag_payload["diagnosis"],
            "evidence": pool_ev,
            "use_memory": True,
            "approval_id": diag_payload["approval_id"],
            "incident_id": diag_payload["incident_id"],
        },
    )
    assert fix_res.status_code == 200
    fix_body = fix_res.json()
    assert fix_body["recovered"] is True
    assert fix_body["wrong_attempts_avoided"] == 2
    assert fix_body["avoided_outage_minutes"] == pytest.approx(1.5)


def test_calculator_reads_real_benchmark_results_json():
    real_results_path = os.path.join(ROOT_DIR, "benchmark", "results.json")
    assert os.path.exists(real_results_path)
    with open(real_results_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    off = raw["summary"]["memory_off"]
    on = raw["summary"]["memory_on"]
    expected_time_reduction = (off["avg_seconds_to_recovery"] - on["avg_seconds_to_recovery"]) / off["avg_seconds_to_recovery"]
    expected_wrong_avoided = off["avg_wrong_attempts"] - on["avg_wrong_attempts"]

    res = impact.calculate_business_impact(
        incidents_per_month=10,
        avg_minutes_to_resolve=20,
        downtime_cost_per_minute=50,
        currency="USD",
        oncall_engineers=2,
    )
    assert res["enabled"] is True
    assert res["rates"]["time_to_fix_reduction_rate"] == pytest.approx(expected_time_reduction)
    assert res["rates"]["wrong_attempts_avoided_per_incident"] == pytest.approx(expected_wrong_avoided)
    assert res["source_text"] == (
        f"Based on our benchmark: {raw['rounds']} rounds across {len(raw['seeds'])} seeds "
        f"({raw['seeds'][0]}-{raw['seeds'][-1]}), memory the only difference. Your results will vary."
    )


def test_business_impact_view_modest_example_defaults():
    view_path = os.path.join(ROOT_DIR, "dashboard", "src", "components", "BusinessImpactView.jsx")
    with open(view_path, "r", encoding="utf-8") as f:
        src = f.read()

    assert "incidentsPerMonth: 8" in src
    assert "avgMinutesToResolve: 40" in src
    assert "downtimeCostPerMinute: 100" in src
    assert "currency: 'USD'" in src
    assert "oncallEngineers: 3" in src
    assert "Example inputs, replace with yours" in src
    assert "Estimate extrapolated from simulated benchmark runs, not a guarantee." in src


def test_readme_and_docs_benchmark_percentages_match_results_json():
    results_path = os.path.join(ROOT_DIR, "benchmark", "results.json")
    with open(results_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    summary = data["summary"]
    off = summary["memory_off"]
    on = summary["memory_on"]

    off_ft = off["first_try_success_rate"] * 100.0
    on_ft = on["first_try_success_rate"] * 100.0
    wrong_cut = round(((off["avg_wrong_attempts"] - on["avg_wrong_attempts"]) / off["avg_wrong_attempts"]) * 100)
    time_cut = round(((off["avg_seconds_to_recovery"] - on["avg_seconds_to_recovery"]) / off["avg_seconds_to_recovery"]) * 100)

    allowed_pcts = {
        f"{off_ft:.1f}%",
        f"{round(off_ft)}%",
        f"{on_ft:.1f}%",
        f"{round(on_ft)}%",
        f"{wrong_cut}%",
        f"{time_cut}%",
    }
    for arm in (off, on):
        for k in ("first_try_success_rate_min", "first_try_success_rate_max"):
            if k in arm:
                v = arm[k] * 100.0
                allowed_pcts.add(f"{v:.1f}%")
                allowed_pcts.add(f"{round(v)}%")
    for ps in data.get("per_seed", []):
        for arm_name in ("memory_off", "memory_on"):
            v = ps[arm_name]["first_try_success_rate"] * 100.0
            allowed_pcts.add(f"{v:.1f}%")
            allowed_pcts.add(f"{round(v)}%")
    for pr in data.get("per_round", []):
        for arm_name in ("memory_off", "memory_on"):
            val = pr[arm_name]["first_try_success_rate"] * 100.0
            allowed_pcts.add(f"{round(val)}%")
            allowed_pcts.add(f"{val:.1f}%")

    doc_paths = [os.path.join(ROOT_DIR, "README.md")]
    docs_dir = os.path.join(ROOT_DIR, "docs")
    if os.path.isdir(docs_dir):
        for fname in sorted(os.listdir(docs_dir)):
            if fname.endswith(".md"):
                doc_paths.append(os.path.join(docs_dir, fname))

    benchmark_line_keywords = (
        "first-try",
        "wrong attempts",
        "time to fix",
        "time-to-fix",
        "memory off",
        "memory on",
        "results.json",
    )

    for path in doc_paths:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        # No stale 41% figure anywhere in README or docs
        assert not re.search(r"(?:^|[^\w])[-−]?41%", content), f"Stale 41% figure found in {path}"

        for line in content.splitlines():
            lower = line.lower()
            if any(kw in lower for kw in benchmark_line_keywords):
                for pct in re.findall(r"\d+(?:\.\d+)?%", line):
                    assert pct in allowed_pcts, (
                        f"Benchmark percentage '{pct}' in {os.path.basename(path)} does not match "
                        f"benchmark/results.json (allowed: {sorted(allowed_pcts)}). Line: {line}"
                    )

    # Verify README Results section includes required methodological statements and exact summary values
    readme_text = open(os.path.join(ROOT_DIR, "README.md"), "r", encoding="utf-8").read()
    results_match = re.search(r"## Results\s+(.*?)(?=\n## |\Z)", readme_text, flags=re.DOTALL)
    assert results_match, "README.md missing '## Results' section"
    results_section = results_match.group(1)

    for pct in re.findall(r"\d+(?:\.\d+)?%", results_section):
        assert pct in allowed_pcts, (
            f"Percentage '{pct}' in README Results section does not match benchmark/results.json"
        )

    lower_res = results_section.lower()
    assert "offline heuristic" in lower_res
    assert "memory is the only difference" in lower_res
    assert f"{data['rounds']} rounds" in lower_res
    assert "5 seeds" in lower_res
    assert "simulated seconds" in lower_res
    assert f"{off['avg_wrong_attempts']:.2f}" in results_section
    assert f"{on['avg_wrong_attempts']:.2f}" in results_section
    assert f"{off['avg_seconds_to_recovery']:.2f}s" in results_section
    assert f"{on['avg_seconds_to_recovery']:.2f}s" in results_section

    how_match = re.search(r"## How We Measure.*?\n(.*?)(?=\n## |\Z)", readme_text, flags=re.DOTALL)
    assert how_match, "README.md missing '## How We Measure' section"
    how_lower = how_match.group(1).lower()
    assert "fixed heuristic" in how_lower
    assert "shuffled" in how_lower
    assert "5 seeds" in how_lower
    assert "simulated seconds" in how_lower
