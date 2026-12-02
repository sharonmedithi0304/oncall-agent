import asyncio
import json
import os
import subprocess
import sys
from unittest.mock import MagicMock

import httpx
import pytest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent import api, audit, core, memory, mcp_server


@pytest.fixture(autouse=True)
def reset_mcp_and_api_state():
    with api.watcher_lock:
        api.INCIDENTS.clear()
    yield
    with api.watcher_lock:
        api.INCIDENTS.clear()


def test_mcp_tools_registered_and_no_apply_or_approve_tool():
    tools = asyncio.run(mcp_server.mcp.list_tools())
    tool_names = {t.name for t in tools}

    expected_tools = {
        "list_incidents",
        "get_incident",
        "get_evidence",
        "search_known_issues",
        "propose_fix",
        "list_pending_approvals",
        "get_audit_log",
        "verify_audit_chain",
    }
    assert expected_tools.issubset(tool_names)

    # Strictly verify NO tool can apply or approve a fix
    forbidden_substrings = ("apply", "approve", "execute", "rollback", "merge")
    for name in tool_names:
        assert not any(sub in name.lower() for sub in forbidden_substrings), (
            f"Forbidden MCP tool detected: {name}"
        )


def test_mcp_read_and_search_tools(monkeypatch):
    with api.watcher_lock:
        api.INCIDENTS.append({
            "id": "inc-mcp-read-1",
            "service": "checkout",
            "source": "datadog",
            "severity": "critical",
            "title": "QueuePool timeout",
            "state": "OPEN",
            "status": "detected",
            "evidence": {
                "incident_detected": True,
                "error_class": "QueuePool limit reached",
                "error_count": 7,
            },
            "policy_decision": {"decision": "NEEDS_APPROVAL", "risk_tier": "medium"},
        })

    # Seed memory
    memory.remember({
        "signature": "QueuePool limit reached|errors|version_same",
        "root_cause": "Connection pool exhaustion",
        "action": "rollback_config",
        "worked": True,
        "after": {"p95_ms": 25},
    })

    # 1. list_incidents
    incs = mcp_server.list_incidents(service="checkout")
    assert len(incs) == 1
    assert incs[0]["id"] == "inc-mcp-read-1"

    # 2. get_incident
    inc = mcp_server.get_incident("inc-mcp-read-1")
    assert inc["title"] == "QueuePool timeout"
    missing = mcp_server.get_incident("inc-does-not-exist")
    assert "error" in missing

    # 3. get_evidence
    ev = mcp_server.get_evidence("inc-mcp-read-1")
    assert ev["error_class"] == "QueuePool limit reached"

    # 4. search_known_issues (memory + Olostep)
    monkeypatch.setenv("OLOSTEP_API_KEY", "olo_mcp_key")

    def mock_post(self, url, headers=None, json=None):
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        resp.json.return_value = {
            "result": {
                "links": [
                    {
                        "title": "Pool Exhaustion Runbook",
                        "url": "https://example.com/runbook",
                        "description": "Rollback pool_hold_s config change.",
                    }
                ]
            }
        }
        return resp

    monkeypatch.setattr(httpx.Client, "post", mock_post)
    search_res = mcp_server.search_known_issues("QueuePool")
    assert len(search_res["memory_matches"]) == 1
    assert search_res["memory_matches"][0]["action"] == "rollback_config"
    assert search_res["research_status"] == "ok"
    assert len(search_res["research_sources"]) == 1


def test_mcp_propose_fix_queues_and_never_applies(monkeypatch):
    # Ensure apply_fix is never invoked even for low-risk action
    def fail_if_called(*args, **kwargs):
        raise AssertionError("MCP propose_fix must NEVER apply a fix!")

    monkeypatch.setattr(core, "apply_fix", fail_if_called)

    proposal = mcp_server.propose_fix(
        action="enable_cache",  # Low-risk action that would auto-apply if not forced to approval queue
        rationale="Cache disabled warning observed in logs",
        incident_id="inc-mcp-queue-1",
        service="checkout",
        confidence=0.95,
    )

    assert proposal["applied"] is False
    assert proposal["status"] == "pending_approval"
    assert proposal["requires_human_approval"] is True
    assert proposal["policy_decision"]["decision"] == "NEEDS_APPROVAL"
    assert proposal["proposed_by"] == "mcp:propose_fix"

    # Verify it landed in approval_queue.json and list_pending_approvals
    queue = mcp_server.load_approval_queue()
    assert len(queue) == 1
    assert queue[0]["proposal_id"] == proposal["proposal_id"]

    pending = mcp_server.list_pending_approvals()
    assert any(p["proposal_id"] == proposal["proposal_id"] for p in pending)


def test_mcp_audit_entries_and_chain_verification():
    mcp_server.list_incidents()
    mcp_server.get_incident("inc-audit-check")
    mcp_server.propose_fix(
        action="rollback_config",
        rationale="Pool hold increased",
        incident_id="inc-audit-check",
    )
    mcp_server.list_pending_approvals()

    entries = mcp_server.get_audit_log()
    actors = {e["actor"] for e in entries}
    assert "mcp:list_incidents" in actors
    assert "mcp:get_incident" in actors
    assert "mcp:propose_fix" in actors
    assert "mcp:list_pending_approvals" in actors

    verify_res = mcp_server.verify_audit_chain()
    assert verify_res["verified"] is True

    # get_audit_log and verify_audit_chain also write their own audit entries
    all_entries = audit.get_audit_log()
    all_actors = {e["actor"] for e in all_entries}
    assert "mcp:get_audit_log" in all_actors
    assert "mcp:verify_audit_chain" in all_actors


def test_mcp_server_stdio_subprocess_startup(tmp_path):
    """Verify `python -m agent.mcp_server` starts cleanly over stdio and handles initialize + tools/list."""
    env = dict(os.environ)
    env["DATA_DIR"] = str(tmp_path / "mcp_stdio_data")

    init_msg = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "pytest-client", "version": "1.0"},
        },
    })
    initialized_notif = json.dumps({
        "jsonrpc": "2.0",
        "method": "notifications/initialized",
    })
    list_msg = json.dumps({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/list",
        "params": {},
    })
    stdin_payload = f"{init_msg}\n{initialized_notif}\n{list_msg}\n"

    proc = subprocess.run(
        [sys.executable, "-m", "agent.mcp_server"],
        cwd=ROOT_DIR,
        env=env,
        input=stdin_payload,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, f"stderr: {proc.stderr}"
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    ids = {msg.get("id"): msg for msg in lines if "id" in msg}
    assert 1 in ids
    assert 2 in ids
    tools = [t["name"] for t in ids[2]["result"]["tools"]]
    assert "propose_fix" in tools
    assert "list_pending_approvals" in tools
    assert not any("apply" in t.lower() or "approve" in t.lower() for t in tools)
