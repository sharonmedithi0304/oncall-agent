import json
import os
import sys
import threading
import time
import urllib.request

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from demo_app.main import app as demo_app
from agent import api
import core, diagnose as dg, memory
from benchmark.run import run_benchmark


@pytest.fixture(scope="session", autouse=True)
def ensure_demo_server():
    running = False
    try:
        res = urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1)
        if res.status == 200:
            running = True
    except Exception:
        pass

    if not running:
        import uvicorn
        config = uvicorn.Config(demo_app, host="127.0.0.1", port=8000, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(40):
            try:
                r = urllib.request.urlopen("http://127.0.0.1:8000/metrics", timeout=1)
                if r.status == 200:
                    break
            except Exception:
                time.sleep(0.1)

    core.reset()
    yield
    core.reset()


def test_seed_loads_only_in_demo_mode(monkeypatch):
    # Outside DEMO_MODE -> memory remains empty
    monkeypatch.delenv("DEMO_MODE", raising=False)
    assert memory.load() == []
    assert memory.ensure_demo_seeded() is False
    assert memory.load() == []

    # Inside DEMO_MODE -> seed loads automatically with source="seeded"
    monkeypatch.setenv("DEMO_MODE", "true")
    assert memory.ensure_demo_seeded() is True
    loaded = memory.load()
    assert len(loaded) == 18
    assert all(entry.get("source") == "seeded" for entry in loaded)


def test_seeded_memory_on_picks_right_fix_and_off_ignores_memory(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    assert memory.ensure_demo_seeded() is True
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    expected = [
        ("pool_exhaustion", "rollback_config", "scale_pool"),
        ("slow_query", "add_index", "restart_service"),
        ("bad_deploy", "rollback_deploy", "rollback_deploy"),
        ("memory_leak", "restart_service", "scale_pool"),
        ("downstream_timeout", "enable_circuit_breaker", "restart_service"),
        ("cache_disabled", "enable_cache", "restart_service"),
    ]

    core.set_fast_mode(True)
    try:
        for fault, expected_on, expected_off in expected:
            core.reset()
            core.break_service(fault)

            _, d_off = dg.diagnose(use_memory=False)
            _, d_on = dg.diagnose(use_memory=True)

            # OFF must ignore memory completely
            assert d_off["memories_recalled"] == 0
            assert d_off["action"] == expected_off
            assert d_off["has_seeded_history"] is False
            assert "first-principles guess" in d_off["why_plan_changed"].lower()

            # ON must recall seeded history and pick the right fix on first try
            assert d_on["memories_recalled"] >= 1
            assert d_on["action"] == expected_on, f"{fault}: expected {expected_on}, got {d_on['action']}"
            assert d_on["has_seeded_history"] is True
            assert "seeded history" in d_on["why_plan_changed"].lower()
            assert any(m.get("source") == "seeded" for m in d_on["past"])
            if fault != "bad_deploy":
                assert d_on["action"] != d_off["action"]
    finally:
        core.set_fast_mode(False)
        core.reset()


def test_reset_to_untrained_and_reset_demo_data_in_demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    api.reset_rate_limiter()
    client = TestClient(api.app)

    try:
        # Startup / trained state has seeded memory
        r_seed = client.post("/api/admin/memory/seed")
        assert r_seed.status_code == 200
        assert r_seed.json()["memory_count"] == 18
        assert len(memory.load()) == 18

        # Reset to untrained empties memory completely
        r_empty = client.post("/api/admin/memory/empty")
        assert r_empty.status_code == 200
        assert r_empty.json()["memory_count"] == 0
        assert memory.load() == []

        # Reset demo data in DEMO_MODE restores the seeded state (not blank)
        r_reset = client.post("/api/admin/reset-demo-data")
        assert r_reset.status_code == 200
        assert len(memory.load()) == 18
        assert all(m.get("source") == "seeded" for m in memory.load())

        # Outside DEMO_MODE, reset-demo-data leaves memory empty
        monkeypatch.delenv("DEMO_MODE", raising=False)
        r_reset_local = client.post("/api/admin/reset-demo-data")
        assert r_reset_local.status_code == 200
        assert memory.load() == []
    finally:
        api.reset_rate_limiter()


def test_benchmark_unaffected_by_seeded_demo_memory(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_MODE", "true")
    assert memory.ensure_demo_seeded() is True

    out_json = str(tmp_path / "bench_results.json")
    out_csv = str(tmp_path / "bench_results.csv")
    res = run_benchmark(rounds=1, seed=42, fast=True, output_json=out_json, output_csv=out_csv)

    # Round 1 must still start untrained for both arms (benchmark memory files do not use seed)
    r1 = res["per_round"][0]
    assert r1["memory_off"]["first_try_success_rate"] == r1["memory_on"]["first_try_success_rate"] == 0.167

    bench_mem_on = os.path.join(os.environ["DATA_DIR"], "benchmark_memory_on.json")
    with open(bench_mem_on, "r", encoding="utf-8") as f:
        entries = json.load(f)
    assert all(e.get("source") != "seeded" for e in entries)
