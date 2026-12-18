import hashlib
import json
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_APPROVAL_TTL_S = 600.0  # 10 minutes
_approval_lock = threading.Lock()


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def _get_store_path(path: Optional[str] = None) -> str:
    if path:
        return path
    return os.path.join(get_data_dir(), "approvals.json")


def _load_store(path: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    p = _get_store_path(path)
    if not os.path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_store(store: Dict[str, Dict[str, Any]], path: Optional[str] = None) -> None:
    p = _get_store_path(path)
    parent = os.path.dirname(os.path.abspath(p))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=2)


def compute_evidence_hash(evidence: Any) -> str:
    """Compute a deterministic SHA-256 digest of incident evidence or proposal payload."""
    try:
        canonical = json.dumps(evidence or {}, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        canonical = str(evidence)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def issue_approval(
    incident_id: str,
    action: str,
    evidence: Any = None,
    ttl_seconds: float = DEFAULT_APPROVAL_TTL_S,
    path: Optional[str] = None,
    payload: Any = None,
) -> Dict[str, Any]:
    """
    Create and persist a single-use, time-bounded approval record tied to
    (incident_id, action, evidence_hash).
    """
    now = time.time()
    rec = {
        "approval_id": f"appr-{uuid.uuid4().hex[:12]}",
        "incident_id": incident_id,
        "action": action,
        "evidence_hash": compute_evidence_hash(evidence),
        "issued_at": now,
        "expires_at": now + float(ttl_seconds),
        "used": False,
    }
    if payload is not None:
        # The exact content that was approved (for code fixes: the diff). Applying anything else is refused.
        rec["payload_hash"] = compute_evidence_hash(payload)
    with _approval_lock:
        store = _load_store(path)
        store[rec["approval_id"]] = rec
        _save_store(store, path)
    return dict(rec)


def get_approval(approval_id: str, path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not approval_id:
        return None
    with _approval_lock:
        store = _load_store(path)
        rec = store.get(approval_id)
        return dict(rec) if rec else None


def consume_approval(
    approval_id: Optional[str],
    action: str,
    incident_id: Optional[str] = None,
    path: Optional[str] = None,
    payload: Any = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Atomically validate and consume an approval record under a lock.
    Checks: existence, unused, unexpired, exact action match, and incident_id match (if provided).
    Any change of action invalidates the approval record permanently.
    """
    if not approval_id or not isinstance(approval_id, str):
        return False, "Missing approval_id", None

    with _approval_lock:
        store = _load_store(path)
        rec = store.get(approval_id)
        if not rec:
            return False, f"Unknown approval_id '{approval_id}'", None

        if rec.get("used"):
            reason = rec.get("invalidated_reason") or "Approval already used"
            return False, reason, dict(rec)

        now = time.time()
        if now > float(rec.get("expires_at", 0)):
            rec["used"] = True
            rec["invalidated_reason"] = "Approval expired"
            store[approval_id] = rec
            _save_store(store, path)
            return False, "Approval expired", dict(rec)

        if rec.get("action") != action:
            msg = f"Approval action mismatch: expected '{rec.get('action')}', got '{action}'"
            rec["used"] = True
            rec["invalidated_reason"] = msg
            store[approval_id] = rec
            _save_store(store, path)
            return False, msg, dict(rec)

        if incident_id is not None and rec.get("incident_id") != incident_id:
            msg = f"Approval incident_id mismatch: expected '{rec.get('incident_id')}', got '{incident_id}'"
            return False, msg, dict(rec)

        if payload is not None or rec.get("payload_hash"):
            if not rec.get("payload_hash") or compute_evidence_hash(payload) != rec.get("payload_hash"):
                msg = "Approval payload mismatch: the fix differs from what was approved"
                rec["used"] = True
                rec["invalidated_reason"] = msg
                store[approval_id] = rec
                _save_store(store, path)
                return False, msg, dict(rec)

        rec["used"] = True
        rec["used_at"] = now
        store[approval_id] = rec
        _save_store(store, path)
        return True, "ok", dict(rec)


def codefix_payload(proposal: Dict[str, Any]) -> Dict[str, Any]:
    """What a code-fix approval covers: the exact diff and the file it targets."""
    proposal = proposal or {}
    return {
        "diff": proposal.get("diff") or "",
        "file": (proposal.get("source_context") or {}).get("file") or "",
    }
