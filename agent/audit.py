import os
import json
import time
import uuid
import hashlib
import shutil
import tempfile
import threading
from typing import Optional, List, Dict, Any

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def get_default_audit_log() -> str:
    return os.path.join(get_data_dir(), "audit.log")


GENESIS_HASH = "0" * 64
_audit_lock = threading.Lock()


def _compute_hash(entry_data: dict, prev_hash: str) -> str:
    """Compute deterministic SHA-256 hash of entry fields + prev_hash."""
    # Exclude 'hash' key if present
    data_to_hash = {k: v for k, v in entry_data.items() if k != "hash"}
    canonical_json = json.dumps(data_to_hash, sort_keys=True, separators=(",", ":"))
    combined = f"{canonical_json}|{prev_hash}"
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def _get_last_hash(log_path: str) -> str:
    """Read the last entry's hash from the audit log, or return GENESIS_HASH if empty/missing."""
    if not os.path.exists(log_path):
        return GENESIS_HASH
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
        if not lines:
            return GENESIS_HASH
        last_entry = json.loads(lines[-1])
        return last_entry.get("hash", GENESIS_HASH)
    except Exception:
        return GENESIS_HASH


def get_head_hash(log_path: Optional[str] = None) -> str:
    """Return the cryptographic head hash of the audit chain."""
    path = log_path or get_default_audit_log()
    return _get_last_hash(path)


def record_audit_event(
    event: str,
    incident_id: Optional[str] = None,
    actor: str = "system",
    details: Optional[Dict[str, Any]] = None,
    log_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Append-only, hash-chained audit logger.
    Events: ingested, detected, diagnosed, policy_decision, approved, rejected, applied, verified, rolled_back.
    """
    path = log_path or get_default_audit_log()
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    with _audit_lock:
        prev_hash = _get_last_hash(path)
        entry_id = f"aud-{uuid.uuid4().hex[:12]}"
        entry = {
            "id": entry_id,
            "timestamp": time.time(),
            "incident_id": incident_id,
            "event": event,
            "actor": actor,
            "details": details or {},
            "prev_hash": prev_hash,
        }
        entry["hash"] = _compute_hash(entry, prev_hash)

        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    # Dispatch to n8n webhook if configured (incident opened, approval needed, approved, applied, verified, rolled back)
    try:
        from agent import n8n
        n8n_event = None
        if event in ("ingested", "detected"):
            n8n_event = "incident_opened"
        elif event == "approval_needed" or (event == "policy_decision" and (details or {}).get("decision") == "NEEDS_APPROVAL"):
            n8n_event = "approval_needed"
        elif event in ("approved", "applied", "verified", "rolled_back"):
            n8n_event = event

        if n8n_event and incident_id:
            n8n.send_n8n_event(n8n_event, incident_id, {"actor": actor, "details": details or {}})
    except Exception:
        pass

    return entry


def get_audit_log(
    incident_id: Optional[str] = None,
    log_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieve audit events, optionally filtered by incident_id."""
    path = log_path or get_default_audit_log()
    if not os.path.exists(path):
        return []

    entries = []
    with _audit_lock:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                    if incident_id is None or e.get("incident_id") == incident_id:
                        entries.append(e)
                except Exception:
                    pass
    return entries


def verify_audit_chain(log_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Verifies the cryptographic integrity of the hash chain in the audit log.
    Returns:
        {
            "verified": bool,
            "total_entries": int,
            "error": str | None,
            "tampered_index": int | None,
        }
    """
    path = log_path or get_default_audit_log()
    if not os.path.exists(path):
        return {"verified": True, "total_entries": 0, "error": None, "tampered_index": None}

    with _audit_lock:
        entries = []
        with open(path, "r", encoding="utf-8") as f:
            for idx, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append((idx, json.loads(line)))
                except Exception as ex:
                    return {
                        "verified": False,
                        "total_entries": len(entries),
                        "tampered_index": idx,
                        "error": f"Invalid JSON on line {idx + 1}: {ex}",
                    }

    expected_prev = GENESIS_HASH
    for i, (line_num, entry) in enumerate(entries):
        prev_hash = entry.get("prev_hash")
        stored_hash = entry.get("hash")

        # 1. Check prev_hash links to previous block's hash
        if prev_hash != expected_prev:
            return {
                "verified": False,
                "total_entries": len(entries),
                "tampered_index": i,
                "stored_hash": prev_hash,
                "computed_hash": expected_prev,
                "mismatch_type": "prev_hash",
                "error": (
                    f"Chain broken at entry index {i} (line {line_num + 1}): "
                    f"prev_hash '{prev_hash}' does not match expected '{expected_prev}'"
                ),
            }

        # 2. Check current entry hash matches freshly computed hash
        computed_hash = _compute_hash(entry, prev_hash)
        if stored_hash != computed_hash:
            return {
                "verified": False,
                "total_entries": len(entries),
                "tampered_index": i,
                "stored_hash": stored_hash,
                "computed_hash": computed_hash,
                "mismatch_type": "entry_hash",
                "error": (
                    f"Tamper detected at entry index {i} (line {line_num + 1}): "
                    f"stored hash '{stored_hash}' does not match recomputed '{computed_hash}'"
                ),
            }

        expected_prev = stored_hash

    return {
        "verified": True,
        "total_entries": len(entries),
        "error": None,
        "tampered_index": None,
    }


def run_tamper_test(log_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Copy the audit log to a temporary file, alter one entry in the COPY,
    run verify_audit_chain on the copy, and return the broken-chain proof.
    Never modifies the real audit log.
    """
    real_path = log_path or get_default_audit_log()
    used_sample_copy = False
    temp_fd, temp_path = tempfile.mkstemp(prefix="audit_tamper_", suffix=".log")
    os.close(temp_fd)

    try:
        has_entries = False
        if os.path.exists(real_path):
            with _audit_lock:
                shutil.copyfile(real_path, temp_path)
            with open(temp_path, "r", encoding="utf-8") as f:
                lines = [ln for ln in f.readlines() if ln.strip()]
            has_entries = len(lines) > 0

        if not has_entries:
            # Real log has no entries yet; populate ONLY the temporary copy so real log stays untouched.
            used_sample_copy = True
            with open(temp_path, "w", encoding="utf-8") as f:
                f.write("")
            record_audit_event(
                "detected",
                incident_id="inc-tamper-demo",
                actor="system:watcher",
                details={"p95_ms": 1420, "errors": 4},
                log_path=temp_path,
            )
            record_audit_event(
                "verified",
                incident_id="inc-tamper-demo",
                actor="system:verification",
                details={"recovered": True, "p95_ms": 24, "errors": 0},
                log_path=temp_path,
            )
            with open(temp_path, "r", encoding="utf-8") as f:
                lines = [ln for ln in f.readlines() if ln.strip()]

        target_idx = 1 if len(lines) > 1 else 0
        entry = json.loads(lines[target_idx])
        original_actor = entry.get("actor", "system")
        tampered_actor = f"{original_actor}:TAMPERED"
        entry["actor"] = tampered_actor
        lines[target_idx] = json.dumps(entry) + "\n"

        with open(temp_path, "w", encoding="utf-8") as f:
            f.writelines(lines)

        copy_result = verify_audit_chain(temp_path)
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass

    real_result = verify_audit_chain(real_path)

    return {
        "tamper_detected": not copy_result.get("verified", True),
        "verified": copy_result.get("verified", False),
        "total_entries": copy_result.get("total_entries", 0),
        "tampered_index": copy_result.get("tampered_index"),
        "stored_hash": copy_result.get("stored_hash"),
        "computed_hash": copy_result.get("computed_hash"),
        "mismatch_type": copy_result.get("mismatch_type"),
        "error": copy_result.get("error"),
        "tampered_field": "actor",
        "original_value": original_actor,
        "altered_value": tampered_actor,
        "used_sample_copy": used_sample_copy,
        "real_log_verified": real_result.get("verified", True),
        "real_log_total_entries": real_result.get("total_entries", 0),
    }
