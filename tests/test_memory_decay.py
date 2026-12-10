import os
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT_DIR, os.path.join(ROOT_DIR, "agent")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import memory  # noqa: E402
import diagnose  # noqa: E402


def _entry(action, worked, age_days, **extra):
    e = {
        "signature": "QueuePool limit reached, connection timed out|errors|version_same",
        "root_cause": "pool",
        "action": action,
        "worked": worked,
        "after": {"p95_ms": 100},
        "ts": time.time() - age_days * 86400,
    }
    e.update(extra)
    return e


EV = {"error_class": "QueuePool limit reached, connection timed out", "error_count": 9}


def _store(tmp_path, entries):
    import json
    p = tmp_path / "mem.json"
    p.write_text(json.dumps(entries))
    return str(p)


def test_learned_memory_decays_but_seeded_does_not():
    old = _entry("rollback_config", True, 60)
    assert 0.2 < memory.weight(old) < 0.3
    assert memory.weight(_entry("rollback_config", True, 0)) > 0.99
    assert memory.weight(_entry("rollback_config", True, 900, source="seeded")) == 1.0


def test_recall_flags_stale_and_wrong_context(tmp_path):
    path = _store(tmp_path, [
        _entry("rollback_config", True, 120),
        _entry("restart_service", False, 1, context={"service": "checkout", "version_changed": True, "config_changed": False}),
        _entry("scale_pool", False, 1),
    ])
    got = {m["action"]: m for m in memory.recall(EV, path=path)}
    assert got["rollback_config"]["stale"] is True
    assert got["restart_service"]["context_mismatch"] is True
    assert got["scale_pool"]["stale"] is False and got["scale_pool"]["context_mismatch"] is False
    assert [m["action"] for m in memory.trusted(list(got.values()))] == ["scale_pool"]


def test_stale_worked_fix_does_not_steer_and_stale_failure_does_not_exclude(tmp_path):
    path = _store(tmp_path, [
        _entry("rollback_config", True, 120),   # stale success: must not be preferred
        _entry("scale_pool", False, 120),       # stale failure: must not exclude scale_pool
    ])
    past = memory.recall(EV, path=path)
    d = diagnose.heuristic(EV, past)
    assert "Recalled" not in d["why_plan_changed"]
    assert d["confidence"] == 0.7


def test_fresh_worked_fix_is_still_preferred(tmp_path):
    path = _store(tmp_path, [_entry("rollback_config", True, 1)])
    d = diagnose.heuristic(EV, memory.recall(EV, path=path))
    assert d["action"] == "rollback_config" and d["confidence"] == 0.85


def test_wrong_context_memory_is_ignored_and_reported(tmp_path):
    ctx = {"service": "checkout", "version_changed": True, "config_changed": False}
    path = _store(tmp_path, [
        _entry("rollback_config", True, 1, context=ctx),
        _entry("rollback_config", True, 1),
    ])
    d = diagnose.heuristic(EV, memory.recall(EV, path=path))
    assert d["action"] == "rollback_config"
    assert "Ignored 1 stale or out-of-context memory" in d["why_plan_changed"]


def test_prompt_marks_ignored_memories(tmp_path):
    path = _store(tmp_path, [_entry("rollback_config", True, 120)])
    assert "IGNORE: stale memory" in memory.as_prompt(memory.recall(EV, path=path))
