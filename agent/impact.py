import json
import os
from typing import Any, Dict, List, Optional

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RESULTS_PATH = os.path.join(ROOT_DIR, "benchmark", "results.json")


def load_benchmark_results(results_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Load benchmark/results.json if present and valid; return None otherwise."""
    path = results_path or DEFAULT_RESULTS_PATH
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        summary = data.get("summary")
        if not isinstance(summary, dict):
            return None
        if not isinstance(summary.get("memory_off"), dict) or not isinstance(summary.get("memory_on"), dict):
            return None
        return data
    except Exception:
        return None


def extract_reduction_rates(benchmark_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Extract time-to-fix reduction and wrong-attempts ON vs OFF from benchmark results."""
    if not isinstance(benchmark_data, dict):
        return None
    summary = benchmark_data.get("summary") or {}
    off = summary.get("memory_off") or {}
    on = summary.get("memory_on") or {}

    try:
        off_seconds = float(off["avg_seconds_to_recovery"])
        on_seconds = float(on["avg_seconds_to_recovery"])
        off_wrong = float(off["avg_wrong_attempts"])
        on_wrong = float(on["avg_wrong_attempts"])
    except (KeyError, TypeError, ValueError):
        return None

    if off_seconds <= 0:
        return None

    time_to_fix_reduction_rate = max(0.0, (off_seconds - on_seconds) / off_seconds)
    wrong_attempts_avoided_per_incident = max(0.0, off_wrong - on_wrong)
    wrong_attempts_reduction_rate = (
        max(0.0, (off_wrong - on_wrong) / off_wrong) if off_wrong > 0 else 0.0
    )

    rounds = benchmark_data.get("rounds")
    seed = benchmark_data.get("seed")
    seeds = benchmark_data.get("seeds")
    per_seed = benchmark_data.get("per_seed") or []

    if isinstance(seeds, list) and len(seeds) > 1:
        source_text = (
            f"Based on our benchmark: {rounds} rounds across {len(seeds)} seeds "
            f"({seeds[0]}-{seeds[-1]}), memory the only difference. Your results will vary."
        )
    else:
        source_text = (
            f"Based on our benchmark: {rounds} rounds, seed {seed}, "
            "memory the only difference. Your results will vary."
        )

    time_cuts = []
    wrong_diffs = []
    for ps in per_seed:
        po = ps.get("memory_off") or {}
        pn = ps.get("memory_on") or {}
        s_off = po.get("avg_seconds_to_recovery")
        s_on = pn.get("avg_seconds_to_recovery")
        w_off = po.get("avg_wrong_attempts")
        w_on = pn.get("avg_wrong_attempts")
        if isinstance(s_off, (int, float)) and s_off > 0 and isinstance(s_on, (int, float)):
            time_cuts.append(max(0.0, (s_off - s_on) / s_off) * 100)
        if isinstance(w_off, (int, float)) and isinstance(w_on, (int, float)):
            wrong_diffs.append(max(0.0, w_off - w_on))

    return {
        "rounds": rounds,
        "seed": seed,
        "seeds": seeds,
        "off_avg_seconds": off_seconds,
        "on_avg_seconds": on_seconds,
        "off_avg_wrong_attempts": off_wrong,
        "on_avg_wrong_attempts": on_wrong,
        "time_to_fix_reduction_rate": time_to_fix_reduction_rate,
        "time_to_fix_reduction_pct": round(time_to_fix_reduction_rate * 100, 1),
        "time_to_fix_reduction_pct_min": round(min(time_cuts), 1) if time_cuts else round(time_to_fix_reduction_rate * 100, 1),
        "time_to_fix_reduction_pct_max": round(max(time_cuts), 1) if time_cuts else round(time_to_fix_reduction_rate * 100, 1),
        "wrong_attempts_avoided_per_incident": wrong_attempts_avoided_per_incident,
        "wrong_attempts_avoided_min": round(min(wrong_diffs), 2) if wrong_diffs else round(wrong_attempts_avoided_per_incident, 2),
        "wrong_attempts_avoided_max": round(max(wrong_diffs), 2) if wrong_diffs else round(wrong_attempts_avoided_per_incident, 2),
        "wrong_attempts_reduction_rate": wrong_attempts_reduction_rate,
        "wrong_attempts_reduction_pct": round(wrong_attempts_reduction_rate * 100, 1),
        "source_text": source_text,
    }


def calculate_business_impact(
    incidents_per_month: float,
    avg_minutes_to_resolve: float,
    downtime_cost_per_minute: float,
    currency: str = "USD",
    oncall_engineers: int = 1,
    benchmark_data: Optional[Dict[str, Any]] = None,
    results_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Compute monthly and annual business impact strictly from benchmark/results.json rates.
    Returns enabled=False when benchmark/results.json is missing or invalid.
    """
    data = benchmark_data if benchmark_data is not None else load_benchmark_results(results_path)
    rates = extract_reduction_rates(data) if data is not None else None
    if not rates:
        return {
            "enabled": False,
            "error": "benchmark/results.json is missing or incomplete. Run the benchmark first to measure reduction rates.",
        }

    incidents = max(0.0, float(incidents_per_month))
    avg_mins = max(0.0, float(avg_minutes_to_resolve))
    cost_per_min = max(0.0, float(downtime_cost_per_minute))
    engineers = max(1, int(oncall_engineers))
    curr = "INR" if str(currency).upper() == "INR" else "USD"

    time_reduction = rates["time_to_fix_reduction_rate"]
    wrong_diff = rates["wrong_attempts_avoided_per_incident"]

    downtime_minutes_before = incidents * avg_mins
    minutes_saved_per_month = downtime_minutes_before * time_reduction
    downtime_minutes_after = max(0.0, downtime_minutes_before - minutes_saved_per_month)

    cost_before_per_month = downtime_minutes_before * cost_per_min
    cost_saved_per_month = minutes_saved_per_month * cost_per_min
    cost_after_per_month = max(0.0, cost_before_per_month - cost_saved_per_month)
    cost_saved_per_year = cost_saved_per_month * 12.0

    wrong_actions_before = incidents * rates["off_avg_wrong_attempts"]
    wrong_actions_after = incidents * rates["on_avg_wrong_attempts"]
    wrong_actions_avoided_per_month = incidents * wrong_diff

    engineer_hours_saved_per_month = minutes_saved_per_month / 60.0
    hours_saved_per_engineer = engineer_hours_saved_per_month / engineers

    return {
        "enabled": True,
        "inputs": {
            "incidents_per_month": incidents,
            "avg_minutes_to_resolve": avg_mins,
            "downtime_cost_per_minute": cost_per_min,
            "currency": curr,
            "oncall_engineers": engineers,
        },
        "rates": rates,
        "outputs": {
            "downtime_minutes_before_per_month": round(downtime_minutes_before, 2),
            "downtime_minutes_after_per_month": round(downtime_minutes_after, 2),
            "minutes_saved_per_month": round(minutes_saved_per_month, 2),
            "cost_before_per_month": round(cost_before_per_month, 2),
            "cost_after_per_month": round(cost_after_per_month, 2),
            "cost_saved_per_month": round(cost_saved_per_month, 2),
            "cost_saved_per_year": round(cost_saved_per_year, 2),
            "wrong_actions_before_per_month": round(wrong_actions_before, 2),
            "wrong_actions_after_per_month": round(wrong_actions_after, 2),
            "wrong_actions_avoided_per_month": round(wrong_actions_avoided_per_month, 2),
            "engineer_hours_saved_per_month": round(engineer_hours_saved_per_month, 2),
            "hours_saved_per_engineer_per_month": round(hours_saved_per_engineer, 2),
        },
        "source_text": rates["source_text"],
    }


def compute_incident_proof(
    diagnosis: Optional[Dict[str, Any]],
    use_memory: bool = True,
    audit_entries: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Compute per-incident proof from recalled failed actions skipped and
    measured failed-attempt durations in the audit log (if any).
    """
    diag = diagnosis or {}
    chosen_action = diag.get("action")

    if not use_memory:
        skipped_actions: List[str] = []
    elif isinstance(diag.get("skipped_failed_actions"), list):
        seen = set()
        skipped_actions = []
        for act in diag["skipped_failed_actions"]:
            if act and act != chosen_action and act not in seen:
                seen.add(act)
                skipped_actions.append(act)
    else:
        seen = set()
        skipped_actions = []
        for m in diag.get("past") or []:
            act = m.get("action")
            if act and not m.get("worked") and act != chosen_action and act not in seen:
                seen.add(act)
                skipped_actions.append(act)

    wrong_attempts_avoided = len(skipped_actions)

    if audit_entries is None:
        try:
            import audit
        except ImportError:
            from agent import audit
        audit_entries = audit.get_audit_log()

    # Scan audit log for failed attempts that have measured durations
    last_applied: Dict[str, tuple] = {}
    durations_by_action: Dict[str, List[float]] = {}
    all_failed_durations: List[float] = []

    for entry in audit_entries or []:
        ev_type = entry.get("event")
        inc_id = entry.get("incident_id")
        details = entry.get("details") or {}
        ts = entry.get("timestamp")

        if ev_type == "applied" and inc_id:
            last_applied[inc_id] = (ts, details.get("action"))
        elif ev_type == "verified" and details.get("recovered") is False:
            act = details.get("action")
            applied_ts = None
            if inc_id and inc_id in last_applied:
                applied_ts, applied_act = last_applied[inc_id]
                if not act:
                    act = applied_act

            dur: Optional[float] = None
            raw_dur = details.get("duration_s")
            if raw_dur is None:
                raw_dur = details.get("seconds_to_resolve")
            if isinstance(raw_dur, (int, float)) and raw_dur > 0:
                dur = float(raw_dur)
            elif isinstance(ts, (int, float)) and isinstance(applied_ts, (int, float)):
                delta = float(ts) - float(applied_ts)
                if delta >= 0.05:
                    dur = delta

            if dur is not None and dur > 0:
                all_failed_durations.append(dur)
                if act:
                    durations_by_action.setdefault(act, []).append(dur)

    avoided_seconds: Optional[float] = None
    avoided_minutes: Optional[float] = None

    if wrong_attempts_avoided > 0 and all_failed_durations:
        matched_secs = 0.0
        matched_any = False
        for act in skipped_actions:
            durs = durations_by_action.get(act)
            if durs:
                matched_secs += sum(durs) / len(durs)
                matched_any = True

        if not matched_any and not durations_by_action:
            # Unattributed failed durations exist in the audit log
            avg_dur = sum(all_failed_durations) / len(all_failed_durations)
            matched_secs = avg_dur * wrong_attempts_avoided
            matched_any = True

        if matched_any and matched_secs > 0:
            avoided_seconds = round(matched_secs, 2)
            raw_mins = matched_secs / 60.0
            avoided_minutes = round(raw_mins, 1) if raw_mins >= 0.1 else round(raw_mins, 2)

    return {
        "wrong_attempts_avoided": wrong_attempts_avoided,
        "skipped_failed_actions": skipped_actions,
        "avoided_outage_seconds": avoided_seconds,
        "avoided_outage_minutes": avoided_minutes,
        "measured_from_run": True,
    }
