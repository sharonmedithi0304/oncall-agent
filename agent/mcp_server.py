import json
import os
import sys
import time
import uuid
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

try:
    from mcp.server.fastmcp import FastMCP
except (ImportError, ModuleNotFoundError):
    from mcp.server.mcpserver import MCPServer as FastMCP

try:
    from agent import approvals, audit, collect, memory, policy, research
except ImportError:
    import approvals, audit, collect, memory, policy, research


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def get_approval_queue_path(path: Optional[str] = None) -> str:
    if path:
        return path
    return os.path.join(get_data_dir(), "approval_queue.json")


def load_approval_queue(path: Optional[str] = None) -> List[Dict[str, Any]]:
    q_path = get_approval_queue_path(path)
    if not os.path.exists(q_path):
        return []
    try:
        with open(q_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_approval_queue(items: List[Dict[str, Any]], path: Optional[str] = None) -> None:
    q_path = get_approval_queue_path(path)
    parent = os.path.dirname(os.path.abspath(q_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(q_path, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


def update_approval_status(
    incident_id: str,
    new_status: str,
    actor: str,
    path: Optional[str] = None,
) -> int:
    """Update matching pending proposals in approval_queue.json when approved/rejected via dashboard or Telegram."""
    items = load_approval_queue(path)
    updated = 0
    now = time.time()
    for item in items:
        if item.get("incident_id") == incident_id and item.get("status") == "pending_approval":
            item["status"] = new_status
            item["resolved_by"] = actor
            item["resolved_at"] = now
            updated += 1
    if updated:
        save_approval_queue(items, path)
    return updated


def _get_loaded_api_module():
    """Return agent.api module only if already loaded in-process (avoids starting background threads in stdio mode)."""
    return sys.modules.get("agent.api") or sys.modules.get("api")


def _load_incidents_store() -> List[Dict[str, Any]]:
    api_mod = _get_loaded_api_module()
    if api_mod is not None and hasattr(api_mod, "INCIDENTS"):
        lock = getattr(api_mod, "watcher_lock", None)
        if lock:
            with lock:
                return [dict(i) for i in api_mod.INCIDENTS]
        return [dict(i) for i in api_mod.INCIDENTS]

    inc_file = os.path.join(get_data_dir(), "incidents.json")
    if os.path.exists(inc_file):
        try:
            with open(inc_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception:
            return []
    return []


def _record_mcp_audit(
    tool_name: str,
    incident_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    event: str = "mcp_tool_call",
) -> None:
    audit.record_audit_event(
        event=event,
        incident_id=incident_id,
        actor=f"mcp:{tool_name}",
        details=details or {"tool": tool_name},
    )


mcp = FastMCP("oncall-agent")


@mcp.tool()
def list_incidents(
    status: Optional[str] = None,
    service: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List known incidents, optionally filtered by status/state or service name."""
    incidents = _load_incidents_store()
    results: List[Dict[str, Any]] = []
    for inc in incidents:
        inc_state = (inc.get("state") or inc.get("status") or "").lower()
        inc_status = (inc.get("status") or "").lower()
        if status:
            target = status.lower()
            if target != inc_state and target != inc_status:
                continue
        if service and (inc.get("service") or "checkout").lower() != service.lower():
            continue
        results.append(inc)

    _record_mcp_audit(
        "list_incidents",
        details={"status_filter": status, "service_filter": service, "count": len(results)},
    )
    return results


@mcp.tool()
def get_incident(incident_id: str) -> Dict[str, Any]:
    """Retrieve full details for a specific incident by ID."""
    incidents = _load_incidents_store()
    found = next((inc for inc in incidents if inc.get("id") == incident_id), None)
    _record_mcp_audit(
        "get_incident",
        incident_id=incident_id,
        details={"found": bool(found)},
    )
    if found is None:
        return {"error": f"Incident '{incident_id}' not found"}
    return found


@mcp.tool()
def get_evidence(incident_id: Optional[str] = None) -> Dict[str, Any]:
    """Get structured telemetry/log evidence for an incident (or collect current live evidence)."""
    ev: Optional[Dict[str, Any]] = None
    if incident_id:
        incidents = _load_incidents_store()
        inc = next((i for i in incidents if i.get("id") == incident_id), None)
        if inc and inc.get("evidence"):
            ev = dict(inc["evidence"])
        elif inc and inc.get("codefix_proposal"):
            ev = {
                "incident_id": incident_id,
                "has_code_bug": True,
                "traceback_info": inc["codefix_proposal"].get("traceback_info"),
                "source_context": inc["codefix_proposal"].get("source_context"),
            }

    if ev is None:
        ev = collect.collect()

    _record_mcp_audit(
        "get_evidence",
        incident_id=incident_id,
        details={"has_incident_id": bool(incident_id), "incident_detected": bool(ev.get("incident_detected") or ev.get("has_code_bug"))},
    )
    return ev


@mcp.tool()
def search_known_issues(query: str, service: Optional[str] = None) -> Dict[str, Any]:
    """
    Search past incident memory AND Olostep web research for known issues and fixes.
    Falls back gracefully if OLOSTEP_API_KEY is missing.
    """
    tokens = [t for t in query.lower().split() if len(t) > 1]
    all_mem = memory.load()
    mem_matches: List[Dict[str, Any]] = []
    for entry in all_mem:
        haystack = " ".join([
            str(entry.get("signature") or ""),
            str(entry.get("root_cause") or ""),
            str(entry.get("action") or ""),
            str(entry.get("exception") or ""),
            str(entry.get("file") or ""),
        ]).lower()
        if not tokens or any(tok in haystack for tok in tokens):
            mem_matches.append(entry)

    search_q = f"{service} {query}".strip() if service else query
    res_info = research.research_query(search_q)

    _record_mcp_audit(
        "search_known_issues",
        details={
            "query": search_q,
            "memory_matches": len(mem_matches),
            "research_status": res_info.get("status"),
            "research_sources": len(res_info.get("sources") or []),
        },
    )

    return {
        "query": search_q,
        "memory_matches": mem_matches[-10:],
        "research_status": res_info.get("status", "research unavailable"),
        "research_sources": res_info.get("sources") or [],
    }


@mcp.tool()
def propose_fix(
    action: str,
    rationale: str,
    incident_id: Optional[str] = None,
    service: str = "checkout",
    diff: Optional[str] = None,
    confidence: float = 0.80,
) -> Dict[str, Any]:
    """
    Create a fix proposal in the human approval queue.
    NEVER applies or approves a fix: human approval via Dashboard or Telegram is always required.
    """
    resolved_inc_id = incident_id or f"inc-mcp-{uuid.uuid4().hex[:6]}"
    is_codefix = (action == "codefix") or bool(diff)

    pol = policy.evaluate_policy(
        action=action,
        confidence=confidence,
        is_codefix=is_codefix,
        source="mcp",
        root_cause=rationale,
    )
    # MCP clients can ONLY propose; never allow AUTO_APPLY from an MCP proposal.
    if pol.get("decision") == "AUTO_APPLY":
        pol = dict(pol)
        pol["decision"] = "NEEDS_APPROVAL"
        reasons = list(pol.get("reasons") or [])
        reasons.append("MCP proposals always require human operator approval via Dashboard or Telegram.")
        pol["reasons"] = reasons

    proposal_id = f"prop-{uuid.uuid4().hex[:8]}"
    approval_rec = approvals.issue_approval(
        incident_id=resolved_inc_id,
        action=action,
        evidence={"rationale": rationale, "diff": diff, "service": service},
    )
    proposal_record: Dict[str, Any] = {
        "proposal_id": proposal_id,
        "approval_id": approval_rec["approval_id"],
        "approval_expires_at": approval_rec["expires_at"],
        "incident_id": resolved_inc_id,
        "service": service,
        "action": action,
        "rationale": rationale,
        "diff": diff,
        "confidence": confidence,
        "status": "pending_approval",
        "applied": False,
        "requires_human_approval": True,
        "approval_channels": ["dashboard", "telegram"],
        "proposed_by": "mcp:propose_fix",
        "policy_decision": pol,
        "created_at": time.time(),
    }

    queue = load_approval_queue()
    queue.append(proposal_record)
    save_approval_queue(queue)

    # Also attach to in-memory incident if api module is active in-process
    api_mod = _get_loaded_api_module()
    if api_mod is not None and hasattr(api_mod, "INCIDENTS"):
        lock = getattr(api_mod, "watcher_lock", None)

        def _attach():
            target = next((i for i in api_mod.INCIDENTS if i.get("id") == resolved_inc_id), None)
            if target is not None:
                target.setdefault("mcp_proposals", []).append(proposal_record)
                if not target.get("policy_decision"):
                    target["policy_decision"] = pol

        if lock:
            with lock:
                _attach()
        else:
            _attach()

    _record_mcp_audit(
        "propose_fix",
        incident_id=resolved_inc_id,
        event="fix_proposed",
        details={
            "proposal_id": proposal_id,
            "action": action,
            "service": service,
            "policy_decision": pol.get("decision"),
            "status": "pending_approval",
            "applied": False,
        },
    )
    return proposal_record


@mcp.tool()
def list_pending_approvals() -> List[Dict[str, Any]]:
    """List all fix proposals currently waiting for human approval in the queue."""
    queue = load_approval_queue()
    pending: List[Dict[str, Any]] = [
        item for item in queue if item.get("status") == "pending_approval"
    ]
    seen_inc_ids = {item.get("incident_id") for item in pending}

    # Include any open incidents awaiting approval in active API state
    for inc in _load_incidents_store():
        inc_id = inc.get("id")
        pol = inc.get("policy_decision") or {}
        if (
            inc.get("state") == "OPEN"
            and pol.get("decision") == "NEEDS_APPROVAL"
            and inc_id not in seen_inc_ids
        ):
            pending.append({
                "proposal_id": f"inc-{inc_id}",
                "incident_id": inc_id,
                "service": inc.get("service", "checkout"),
                "action": (inc.get("diagnosis") or {}).get("action") or ("codefix" if inc.get("type") == "codefix" else "unknown"),
                "rationale": (inc.get("diagnosis") or {}).get("root_cause") or inc.get("title"),
                "status": "pending_approval",
                "requires_human_approval": True,
                "policy_decision": pol,
            })

    _record_mcp_audit(
        "list_pending_approvals",
        details={"pending_count": len(pending)},
    )
    return pending


@mcp.tool()
def get_audit_log(
    incident_id: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Read entries from the tamper-evident SHA-256 audit log, optionally filtered by incident_id."""
    entries = audit.get_audit_log(incident_id=incident_id)
    if limit and limit > 0:
        entries = entries[-limit:]
    _record_mcp_audit(
        "get_audit_log",
        incident_id=incident_id,
        details={"returned": len(entries), "limit": limit},
    )
    return entries


@mcp.tool()
def verify_audit_chain() -> Dict[str, Any]:
    """Verify the SHA-256 cryptographic hash-chain integrity of the audit log."""
    res = audit.verify_audit_chain()
    _record_mcp_audit(
        "verify_audit_chain",
        details={"verified": res.get("verified"), "total_entries": res.get("total_entries")},
    )
    return res


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
