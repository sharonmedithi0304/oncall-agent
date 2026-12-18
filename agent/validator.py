from typing import Any, Dict, List, Optional

try:
    from agent import policy
except ImportError:
    import policy

ALLOWED_ACTIONS = (
    "rollback_config",
    "scale_pool",
    "restart_service",
    "add_index",
    "rollback_deploy",
    "enable_circuit_breaker",
    "enable_cache",
    "free_disk_space",
    "rotate_certificate",
    "enable_request_backoff",
    "investigate",
)

REMEDIATION_ACTIONS = (
    "rollback_config",
    "scale_pool",
    "restart_service",
    "add_index",
    "rollback_deploy",
    "enable_circuit_breaker",
    "enable_cache",
    "free_disk_space",
    "rotate_certificate",
    "enable_request_backoff",
)

REVERSIBLE_ACTIONS = {
    "rollback_config": "Reset config / restore pre-fix snapshot",
    "scale_pool": "Restore pool size / pre-fix snapshot",
    "restart_service": "Restore pre-fix service state",
    "add_index": "Restore pre-fix database index state",
    "rollback_deploy": "Restore previous release version",
    "enable_circuit_breaker": "Restore circuit breaker state",
    "enable_cache": "Restore cache toggle state",
    "free_disk_space": "Restore pre-fix service state (disk cleanup is not undone; incident rolls back to reset state)",
    "rotate_certificate": "Restore previous certificate state",
    "enable_request_backoff": "Restore request-rate configuration",
    "investigate": "Read-only investigation (no state mutation)",
}

FIX_DESCRIPTIONS = {
    "rollback_config": "Roll back the last config change (connections held too long).",
    "scale_pool": "Increase the DB connection pool size to handle concurrency.",
    "restart_service": "Restart the service process to purge memory leak and reset state.",
    "add_index": "Add missing database index on orders(item) for slow query resolution.",
    "rollback_deploy": "Roll back recent bad deployment to previous stable release (v3.8.2).",
    "enable_circuit_breaker": "Enable circuit breaker on payment-gateway to prevent cascading timeouts.",
    "enable_cache": "Enable cache layer to reduce direct database load.",
    "free_disk_space": "Free disk space on the data volume (rotate and purge old logs and temp files).",
    "rotate_certificate": "Renew and rotate the expired TLS certificate for inventory-api.",
    "enable_request_backoff": "Enable retry with exponential backoff and request throttling toward inventory-api.",
    "investigate": "Investigate alert: verify monitoring probe health, network connectivity, and query raw telemetry.",
}


def validate_action_whitelist(action: Any) -> bool:
    """Ensure action is a string in ALLOWED_ACTIONS; raise ValueError otherwise."""
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        raise ValueError(f"Action '{action}' is not in the allowed whitelist")
    return True


def validate_remediation_action(action: Any) -> bool:
    """Ensure action is an executable remediation action in REMEDIATION_ACTIONS."""
    if not isinstance(action, str) or action not in REMEDIATION_ACTIONS:
        raise ValueError(f"Action '{action}' is not an allowed remediation action")
    return True


def _candidate_order(evidence: Dict[str, Any], fault_orders: Optional[Dict[str, List[str]]] = None) -> List[str]:
    err_class = evidence.get("error_class", "") or ""
    symptom = evidence.get("symptom_type", "") or ""
    v_changed = bool(evidence.get("version_changed", False))

    if "disk full" in err_class:
        return list((fault_orders or {}).get("disk_full", ["restart_service", "scale_pool", "free_disk_space"]))
    if "certificate" in err_class:
        return list((fault_orders or {}).get("cert_expired", ["restart_service", "rollback_config", "rotate_certificate"]))
    if "rate limit" in err_class:
        return list((fault_orders or {}).get("rate_limited", ["restart_service", "scale_pool", "enable_request_backoff"]))

    if fault_orders:
        if v_changed or "NullReference" in err_class:
            return list(fault_orders.get("bad_deploy", ["rollback_deploy", "restart_service", "rollback_config"]))
        if "payment-gateway" in err_class or "downstream" in err_class:
            return list(fault_orders.get("downstream_timeout", ["restart_service", "scale_pool", "enable_circuit_breaker"]))
        if "QueuePool" in err_class or evidence.get("last_config_change"):
            return list(fault_orders.get("pool_exhaustion", ["scale_pool", "restart_service", "rollback_config"]))
        if symptom == "creeping-latency" or "memory" in err_class:
            return list(fault_orders.get("memory_leak", ["scale_pool", "rollback_config", "restart_service"]))
        if "slow query" in err_class:
            return list(fault_orders.get("slow_query", ["restart_service", "scale_pool", "add_index"]))
        if "cache" in err_class:
            return list(fault_orders.get("cache_disabled", ["restart_service", "scale_pool", "enable_cache"]))
        return list(fault_orders.get("default", ["restart_service", "scale_pool", "rollback_config"]))

    if v_changed or "NullReference" in err_class:
        return ["rollback_deploy", "restart_service", "rollback_config"]
    if "payment-gateway" in err_class or "downstream" in err_class:
        return ["restart_service", "scale_pool", "enable_circuit_breaker"]
    if "QueuePool" in err_class or evidence.get("last_config_change"):
        return ["scale_pool", "restart_service", "rollback_config"]
    if symptom == "creeping-latency" or "memory" in err_class:
        return ["scale_pool", "rollback_config", "restart_service"]
    if "slow query" in err_class:
        return ["restart_service", "scale_pool", "add_index"]
    if "cache" in err_class:
        return ["restart_service", "scale_pool", "enable_cache"]
    return ["restart_service", "scale_pool", "rollback_config"]


def _pick_next_safe_action(
    evidence: Dict[str, Any],
    past: List[Dict[str, Any]],
    session_tried: set,
    failed_in_past: set,
    fault_orders: Optional[Dict[str, List[str]]] = None,
) -> str:
    worked_in_past = [
        m.get("action")
        for m in past
        if m.get("worked") and m.get("action") in ALLOWED_ACTIONS
    ]
    for a in reversed(worked_in_past):
        if a not in session_tried and a not in failed_in_past:
            return a

    order = _candidate_order(evidence, fault_orders=fault_orders)
    for a in order:
        if a in ALLOWED_ACTIONS and a not in session_tried and a not in failed_in_past:
            return a

    for a in REMEDIATION_ACTIONS:
        if a not in session_tried and a not in failed_in_past:
            return a

    for a in order:
        if a in ALLOWED_ACTIONS and a not in session_tried:
            return a

    return order[0] if order else "investigate"


def validate_diagnosis(
    diagnosis: Dict[str, Any],
    evidence: Dict[str, Any],
    past: Optional[List[Dict[str, Any]]] = None,
    tried_actions: Optional[List[str]] = None,
    external_source: Optional[str] = None,
    fault_orders: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    """
    Deterministic safety validator placed between diagnosis (Gemini or offline) and remediation.
    Checks:
      1. Action is in ALLOWED_ACTIONS whitelist.
      2. Action has not already failed in THIS incident (tried_actions).
      3. Action is not recorded as failed in recalled similar incidents (unless nothing else is left).
      4. Action is reversible (has a rollback path).
      5. Policy tier & min confidence evaluation.
      6. Requires human approval flag.
    """
    d = dict(diagnosis or {})
    ev = evidence or {}
    past_list = [m for m in (past or []) if not (m.get('stale') or m.get('context_mismatch'))]
    session_tried = set(tried_actions or [])
    failed_in_past = {
        m.get("action")
        for m in past_list
        if not m.get("worked") and m.get("action")
    }

    proposed_action = d.get("action")
    in_whitelist = isinstance(proposed_action, str) and proposed_action in ALLOWED_ACTIONS
    not_failed_here = proposed_action not in session_tried
    not_failed_memory = proposed_action not in failed_in_past
    reversible = proposed_action in REVERSIBLE_ACTIONS

    # Check if there is any safe alternative if the action failed in memory
    order = _candidate_order(ev, fault_orders=fault_orders)
    available_safe = [
        a for a in (list(dict.fromkeys(order + list(REMEDIATION_ACTIONS))))
        if a in ALLOWED_ACTIONS and a not in session_tried and a not in failed_in_past
    ]

    override_reasons: List[str] = []
    rejected_non_whitelisted = False

    if not in_whitelist:
        rejected_non_whitelisted = True
        override_reasons.append(
            f"Rejected non-whitelisted action '{proposed_action}'"
        )
    elif not reversible:
        rejected_non_whitelisted = True
        override_reasons.append(
            f"Action '{proposed_action}' has no verified rollback path"
        )
    elif not not_failed_here:
        override_reasons.append(
            f"Action '{proposed_action}' already failed in this incident"
        )
    elif not not_failed_memory and available_safe:
        override_reasons.append(
            f"Action '{proposed_action}' previously failed on similar recalled incidents"
        )

    if override_reasons:
        safe_action = _pick_next_safe_action(
            ev,
            past_list,
            session_tried,
            failed_in_past,
            fault_orders=fault_orders,
        )
        d["validator_overrode"] = True
        d["validator_rejected"] = rejected_non_whitelisted
        d["original_action"] = proposed_action
        d["action"] = safe_action
        d["proposed_fix"] = FIX_DESCRIPTIONS.get(safe_action, d.get("proposed_fix") or f"Apply fix: {safe_action}")
        reason_text = f"{'; '.join(override_reasons)}; overrode with safe action '{safe_action}'."
        d["validator_reason"] = reason_text
        existing_why = d.get("why_plan_changed") or ""
        if reason_text not in existing_why:
            d["why_plan_changed"] = (
                f"{reason_text} ({existing_why})" if existing_why else reason_text
            )
    else:
        d["validator_overrode"] = False
        d["validator_rejected"] = False
        d["validator_reason"] = None

    final_action = d.get("action")
    conf = float(d.get("confidence", 0.7) or 0.7)
    pol = policy.evaluate_policy(
        action=final_action or "unknown",
        confidence=conf,
        evidence=ev,
        memory_matches=past_list,
        source=external_source,
        root_cause=d.get("root_cause"),
    )

    # Check if policy min_confidence was violated for auto-apply
    if d.get("validator_overrode") and pol.get("decision") == "AUTO_APPLY":
        pol = dict(pol)
        pol["decision"] = "NEEDS_APPROVAL"
        pol["reasons"] = list(pol.get("reasons") or []) + [
            "Validator overrode the model; human approval required."
        ]

    d["policy_decision"] = pol
    d["requires_human_approval"] = pol.get("decision") != "AUTO_APPLY"
    d["validator_checks"] = {
        "in_whitelist": final_action in ALLOWED_ACTIONS,
        "original_in_whitelist": in_whitelist,
        "not_failed_this_incident": final_action not in session_tried,
        "not_failed_in_recalled_memory": (final_action not in failed_in_past) or (not available_safe),
        "reversible": final_action in REVERSIBLE_ACTIONS,
        "rollback_path": REVERSIBLE_ACTIONS.get(final_action),
        "policy_tier": pol.get("risk_tier"),
        "min_confidence": pol.get("min_confidence"),
        "confidence": conf,
        "requires_human_approval": d["requires_human_approval"],
    }
    return d
