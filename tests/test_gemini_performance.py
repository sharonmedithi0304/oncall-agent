import json
import os
import sys
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent import api
import diagnose as dg


@pytest.fixture(autouse=True)
def _silence_background_watcher(monkeypatch):
    """Prevent background api._watcher from calling mocked Gemini during unit tests."""
    monkeypatch.setattr(api.core, "status", lambda: {"p95_ms": 20, "errors": 0, "active_faults": []})


def _sample_evidence():
    return {
        "incident_detected": True,
        "error_count": 6,
        "error_class": "QueuePool limit reached, connection timed out",
        "top_errors": [["QueuePool limit reached, connection timed out", 6]],
        "symptom_type": "errors",
        "version_changed": False,
        "last_config_change": {"msg": "config changed", "pool_hold_s": 2},
        "p95_before_ms": 25,
        "p95_after_ms": 1800,
    }


def test_hanging_gemini_respects_20s_budget_and_falls_back_honestly(monkeypatch):
    dg.clear_gemini_cache()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.setattr(dg, "collect", _sample_evidence)

    models_called = []

    class HangingModels:
        def generate_content(self, model, contents, config=None):
            models_called.append(model)
            time.sleep(30)
            return SimpleNamespace(text="{}")

    class HangingClient:
        def __init__(self, api_key=None, http_options=None):
            self.models = HangingModels()

    import google.genai as genai_mod
    monkeypatch.setattr(genai_mod, "Client", HangingClient)

    t0 = time.monotonic()
    _, d = dg.diagnose(use_memory=False)
    elapsed = time.monotonic() - t0

    assert elapsed <= 21.5, f"Diagnosis exceeded 20s budget: {elapsed:.2f}s"
    assert d["model_used"] == "offline-heuristic (Gemini timed out)"
    assert d.get("gemini_fallback") is True
    assert d["action"] == "scale_pool"
    # Smallest/fastest model tried first, and no model retried more than once
    assert models_called[0] == "gemini-3.1-flash-lite"
    assert len(models_called) == len(set(models_called))


def test_503_on_first_model_falls_back_to_second_model(monkeypatch):
    dg.clear_gemini_cache()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.setattr(dg, "collect", _sample_evidence)

    # Seed research cache with long (>200 char) snippet to verify prompt truncation
    long_snip = "A" * 350
    monkeypatch.setattr(
        dg,
        "_get_cached_olostep_sources",
        lambda ev, service: [
            {"title": "SQLAlchemy Docs", "url": "https://docs.sqlalchemy.org/pool", "snippet": long_snip}
        ],
    )

    calls = []

    class FallbackModels:
        def generate_content(self, model, contents, config=None):
            calls.append({"model": model, "contents": contents, "config": config})
            if len(calls) == 1:
                raise RuntimeError("503 Service Unavailable")
            return SimpleNamespace(
                text=json.dumps({
                    "root_cause": "DB connections held for 2s causing QueuePool timeout",
                    "confidence": 0.92,
                    "evidence_used": ["QueuePool timeout", "pool_hold_s=2"],
                    "action": "rollback_config",
                    "proposed_fix": "Revert pool_hold_s config change.",
                    "why_plan_changed": "Config change directly caused pool starvation.",
                })
            )

    class FallbackClient:
        def __init__(self, api_key=None, http_options=None):
            self.models = FallbackModels()

    import google.genai as genai_mod
    monkeypatch.setattr(genai_mod, "Client", FallbackClient)

    _, d = dg.diagnose(use_memory=False)
    assert len(calls) == 2
    assert calls[0]["model"] == "gemini-3.1-flash-lite"
    assert calls[1]["model"] == "gemini-3.5-flash-lite"
    assert d["model_used"] == "gemini-3.5-flash-lite"
    assert d["action"] == "rollback_config"
    assert calls[1]["config"]["max_output_tokens"] == 400
    assert calls[1]["config"]["response_mime_type"] == "application/json"
    # Research snippet in prompt is truncated to 200 chars
    assert ("A" * 201) not in calls[1]["contents"]
    assert ("A" * 200) in calls[1]["contents"]


def test_off_and_on_diagnoses_and_olostep_run_in_parallel(monkeypatch):
    dg.clear_gemini_cache()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.setenv("OLOSTEP_API_KEY", "fake-olo-key")
    monkeypatch.setattr(dg, "collect", _sample_evidence)

    def slow_llm(ev, past, research_sources=None, deadline=None):
        time.sleep(0.5)
        return {
            "root_cause": "Pool exhaustion",
            "confidence": 0.88,
            "evidence_used": ["QueuePool limit"],
            "action": "rollback_config" if past else "scale_pool",
            "proposed_fix": "Fix pool",
            "why_plan_changed": "Test parallel",
            "model_used": "gemini-3.1-flash-lite",
        }

    def slow_research(**kwargs):
        time.sleep(0.5)
        return {
            "status": "ok",
            "query": "pool exhaustion fix",
            "sources": [{"title": "Pool Guide", "url": "https://example.com/pool", "snippet": "Release DB conns"}],
        }

    monkeypatch.setattr(dg, "_llm", slow_llm)
    monkeypatch.setattr(dg.research, "research_incident", slow_research)

    # Sequential OFF (0.5s LLM || 0.5s Olostep = 0.5s) + ON (0.5s) would be >= 1.0s;
    # Parallel diagnose_both must finish in ~0.5s (strictly < 0.9s)
    t0 = time.monotonic()
    res = dg.diagnose_both()
    elapsed = time.monotonic() - t0

    assert elapsed < 0.9, f"Expected parallel execution (<0.9s), took {elapsed:.2f}s"
    assert res["off"]["action"] == "scale_pool"
    assert res["on"]["model_used"] == "gemini-3.1-flash-lite"
    assert len(res["off"]["research_sources"]) == 1

    # Also verify /api/diagnose/both endpoint returns both arms cleanly
    dg.clear_gemini_cache()
    monkeypatch.setattr(api.dg, "diagnose_both", lambda **kw: res)
    monkeypatch.setattr(api.memory, "recall", lambda ev: [])
    client = TestClient(api.app)
    r = client.post("/api/diagnose/both")
    assert r.status_code == 200
    body = r.json()
    assert "off" in body and "on" in body
    assert body["off"]["diagnosis"]["action"] == "scale_pool"


def test_gemini_cache_hit_returns_instantly(monkeypatch):
    dg.clear_gemini_cache()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key")
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.setattr(dg, "collect", _sample_evidence)

    call_count = 0

    class SlowOnceModels:
        def generate_content(self, model, contents, config=None):
            nonlocal call_count
            call_count += 1
            time.sleep(0.35)
            return SimpleNamespace(
                text=json.dumps({
                    "root_cause": "Pool exhaustion",
                    "confidence": 0.9,
                    "evidence_used": ["QueuePool"],
                    "action": "scale_pool",
                    "proposed_fix": "Scale pool",
                    "why_plan_changed": "Cached test",
                })
            )

    class SlowOnceClient:
        def __init__(self, api_key=None, http_options=None):
            self.models = SlowOnceModels()

    import google.genai as genai_mod
    monkeypatch.setattr(genai_mod, "Client", SlowOnceClient)

    t1 = time.monotonic()
    _, d1 = dg.diagnose(use_memory=False)
    first_elapsed = time.monotonic() - t1
    assert call_count == 1
    assert first_elapsed >= 0.30
    assert d1["model_used"] == "gemini-3.1-flash-lite"

    t2 = time.monotonic()
    _, d2 = dg.diagnose(use_memory=False)
    second_elapsed = time.monotonic() - t2
    assert call_count == 1  # Cache hit — no second Gemini call
    assert second_elapsed < 0.08
    assert d2["action"] == d1["action"]
    assert d2["model_used"] == "gemini-3.1-flash-lite"
