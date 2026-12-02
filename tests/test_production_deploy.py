import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent import api, codefix


def test_health_endpoint(monkeypatch):
    client = TestClient(api.app)

    monkeypatch.delenv("DEMO_MODE", raising=False)
    r_off = client.get("/api/health")
    assert r_off.status_code == 200
    data_off = r_off.json()
    assert data_off["status"] == "ok"
    assert isinstance(data_off["version"], str) and len(data_off["version"]) > 0
    assert data_off["demo_mode"] is False
    assert isinstance(data_off["uptime"], (int, float))
    assert data_off["uptime"] >= 0

    monkeypatch.setenv("DEMO_MODE", "true")
    r_on = client.get("/api/health")
    assert r_on.status_code == 200
    assert r_on.json()["demo_mode"] is True


def test_static_dashboard_and_spa_fallback(tmp_path, monkeypatch):
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>OnCall SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('oncall');", encoding="utf-8")

    monkeypatch.setattr(api, "DASHBOARD_DIST", str(dist_dir))
    client = TestClient(api.app)

    # Root serves index.html
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "OnCall SPA" in r_root.text

    # Built static asset served directly
    r_asset = client.get("/assets/app.js")
    assert r_asset.status_code == 200
    assert "console.log('oncall')" in r_asset.text

    # Unknown frontend route falls back to index.html
    r_spa = client.get("/incidents/inc-123")
    assert r_spa.status_code == 200
    assert "OnCall SPA" in r_spa.text

    # Unknown API route returns 404 JSON, never SPA index.html
    r_api_missing = client.get("/api/nonexistent-endpoint")
    assert r_api_missing.status_code == 404
    assert "OnCall SPA" not in r_api_missing.text


def test_demo_mode_blocks_git_push_and_pr(monkeypatch, tmp_path):
    # Isolate git commands to a temporary git repository inside tmp_path
    repo_dir = tmp_path / "demo_git_repo"
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/my-org/oncall-agent.git"], cwd=str(repo_dir), check=True, capture_output=True)
    target_dir = repo_dir / "demo_app"
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / "checkout_logic.py"
    target_file.write_text("# initial\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=str(repo_dir), check=True, capture_output=True)
    target_file.write_text("# patched\n", encoding="utf-8")

    monkeypatch.setenv("GIT_REPO_DIR", str(repo_dir))
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_should_not_be_used_in_demo")

    def fail_urlopen(*args, **kwargs):
        raise AssertionError("GitHub PR API must not be called in DEMO_MODE")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)

    proposal = {
        "incident_id": "inc-demo-block",
        "summary": "Fix in demo mode",
        "diff": "+ # patched",
        "traceback_info": {"file": "demo_app/checkout_logic.py", "exception": "KeyError"},
    }
    res = codefix.handle_git_pr(
        branch="fix/inc-demo-block",
        proposal=proposal,
        commit_msg="fix: demo local only",
        pr_title="fix: demo local only",
    )
    assert res["committed"] is True
    assert res["pushed"] is False
    assert res["opened"] is False
    assert res["pr_url"] is None
    assert "DEMO_MODE" in (res.get("reason") or "")

    # Direct remote git commands are also blocked
    with pytest.raises(RuntimeError, match="DEMO_MODE"):
        codefix._run_git_cmd(["push", "origin", "fix/inc-demo-block"])


def test_demo_mode_rate_limiter_returns_429(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    api.reset_rate_limiter()
    monkeypatch.setattr(api, "execute_rollback", lambda inc_id, actor="human:operator", reason="": {"status": "rolled_back", "incident_id": inc_id})

    client = TestClient(api.app)
    try:
        for i in range(30):
            r = client.post("/api/rollback", json={"incident_id": f"inc-rl-{i}"})
            assert r.status_code == 200, f"Write {i + 1} unexpectedly failed: {r.status_code} {r.text}"

        r_blocked = client.post("/api/rollback", json={"incident_id": "inc-rl-31"})
        assert r_blocked.status_code == 429
        assert "Rate limit exceeded" in r_blocked.json()["detail"]

        # Read endpoints remain allowed
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
    finally:
        api.reset_rate_limiter()


def test_demo_mode_webhook_refuses_default_secret(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    api.reset_rate_limiter()
    monkeypatch.setattr(
        api.dg,
        "diagnose",
        lambda *args, **kwargs: (
            {"incident_detected": True},
            {"action": "scale_pool", "confidence": 0.8, "root_cause": "test"},
        ),
    )

    client = TestClient(api.app)
    try:
        # Unset WEBHOOK_SECRET -> refuses even if caller sends dev-secret
        monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
        r_unset = client.post(
            "/api/ingest/generic",
            json={"title": "Alert", "service": "checkout"},
            headers={"X-Webhook-Secret": "dev-secret"},
        )
        assert r_unset.status_code == 503

        # Explicit dev-secret -> still refused in DEMO_MODE
        monkeypatch.setenv("WEBHOOK_SECRET", "dev-secret")
        r_default = client.post(
            "/api/ingest/generic",
            json={"title": "Alert", "service": "checkout"},
            headers={"X-Webhook-Secret": "dev-secret"},
        )
        assert r_default.status_code == 503

        # Custom non-default WEBHOOK_SECRET -> rejects wrong secret with 401, accepts matching secret with 200
        monkeypatch.setenv("WEBHOOK_SECRET", "custom-demo-webhook-secret")
        r_bad = client.post(
            "/api/ingest/generic",
            json={"title": "Alert", "service": "checkout"},
            headers={"X-Webhook-Secret": "dev-secret"},
        )
        assert r_bad.status_code == 401

        r_ok = client.post(
            "/api/ingest/generic",
            json={"title": "Alert", "service": "checkout"},
            headers={"X-Webhook-Secret": "custom-demo-webhook-secret"},
        )
        assert r_ok.status_code == 200
    finally:
        api.reset_rate_limiter()
