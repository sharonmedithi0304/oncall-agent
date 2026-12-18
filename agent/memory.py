import json, os, time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = "memory.json"
SEED_PATH = os.path.join(ROOT_DIR, "seed", "memory_seed.json")


def is_demo_mode() -> bool:
    return str(os.environ.get("DEMO_MODE", "")).strip().lower() in ("1", "true", "yes", "on")


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def _get_path(path=None):
    if path:
        return path
    if "MEMORY_PATH" in os.environ:
        return os.environ["MEMORY_PATH"]
    return os.path.join(get_data_dir(), PATH)


def load(path=None):
    p = _get_path(path)
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []


def signature(ev):
    if ev.get("codefix") or ev.get("has_code_bug"):
        exc = ev.get("code_exception") or ev.get("exception") or "Exception"
        f = ev.get("code_file") or ev.get("file") or "checkout_logic.py"
        return f"codefix|{exc}|{os.path.basename(f)}"

    err_class = ev.get("error_class")
    if not err_class:
        top_errors = ev.get("top_errors") or []
        err_class = top_errors[0][0] if top_errors else "none"

    symptom = ev.get("symptom_type")
    if not symptom:
        if ev.get("error_count", 0) > 0:
            symptom = "errors"
        elif ev.get("memory_trend") == "critical" or ev.get("latency_trend") == "creeping":
            symptom = "creeping-latency"
        else:
            symptom = "latency-only"

    v_tag = "version_changed" if ev.get("version_changed") else "version_same"
    return f"{err_class}|{symptom}|{v_tag}"


HALF_LIFE_DAYS_DEFAULT = 30.0
STALE_WEIGHT = 0.25


def half_life_days():
    try:
        v = float(os.environ.get("MEMORY_HALF_LIFE_DAYS", HALF_LIFE_DAYS_DEFAULT))
        return v if v > 0 else HALF_LIFE_DAYS_DEFAULT
    except (TypeError, ValueError):
        return HALF_LIFE_DAYS_DEFAULT


def weight(entry, now=None):
    """Trust weight in (0, 1]. Learned memories halve every MEMORY_HALF_LIFE_DAYS (default 30).
    Curated seeded history and entries without a timestamp do not decay."""
    if entry.get("source") == "seeded":
        return 1.0
    ts = entry.get("ts")
    if not isinstance(ts, (int, float)):
        return 1.0
    age_days = max(0.0, ((now if now is not None else time.time()) - ts) / 86400.0)
    return 0.5 ** (age_days / half_life_days())


def context(ev):
    """The environment a fix was learned in. Stored with each new memory."""
    return {
        "service": ev.get("service") or "checkout",
        "version_changed": bool(ev.get("version_changed")),
        "config_changed": bool(ev.get("last_config_change")),
    }


def context_matches(entry, ev):
    """True when the entry has no stored context (older memories) or its context equals the current one."""
    stored = entry.get("context")
    if not isinstance(stored, dict):
        return True
    now_ctx = context(ev)
    return all(stored[k] == now_ctx[k] for k in stored if k in now_ctx)


def is_trusted(entry):
    return not entry.get("stale") and not entry.get("context_mismatch")


def recall(ev, path=None, now=None):
    """Memories with the same signature, annotated (not removed) with weight, stale and
    context_mismatch so the UI and prompts can show why a memory was ignored."""
    sig = signature(ev)
    out = []
    for m in load(path=path):
        if m.get("signature") != sig:
            continue
        m = dict(m)
        w = weight(m, now=now)
        m["weight"] = round(w, 3)
        m["stale"] = w < STALE_WEIGHT
        m["context_mismatch"] = not context_matches(m, ev)
        out.append(m)
    return out


def trusted(past):
    """Memories that may influence the next fix: fresh and from a matching context."""
    return [m for m in (past or []) if is_trusted(m)]


def remember(entry, path=None):
    p = _get_path(path)
    mem = load(path=p)
    entry["ts"] = time.time()
    mem.append(entry)
    parent = os.path.dirname(os.path.abspath(p))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(mem, f, indent=2)


def clear(path=None):
    p = _get_path(path)
    if os.path.exists(p):
        try:
            os.remove(p)
        except Exception:
            pass


def load_seed(seed_path=None):
    sp = seed_path or SEED_PATH
    if not os.path.exists(sp):
        return []
    try:
        with open(sp, "r", encoding="utf-8") as f:
            entries = json.load(f)
        if not isinstance(entries, list):
            return []
        normalized = []
        for item in entries:
            if isinstance(item, dict):
                entry = dict(item)
                entry.setdefault("source", "seeded")
                normalized.append(entry)
        return normalized
    except Exception:
        return []


def seed_memory(path=None, seed_path=None, force=False):
    """Populate memory store from seed/memory_seed.json."""
    p = _get_path(path)
    if not force and load(path=p):
        return load(path=p)
    entries = load_seed(seed_path=seed_path)
    parent = os.path.dirname(os.path.abspath(p))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2)
    return entries


def ensure_demo_seeded(path=None):
    """When DEMO_MODE=true and default memory is empty, load seed/memory_seed.json."""
    if not is_demo_mode() or path is not None:
        return False
    if load():
        return False
    return bool(seed_memory(force=True))


def as_prompt(past):
    if not past:
        return "No past incidents."
    def note(m):
        if m.get("context_mismatch"):
            return " | IGNORE: learned in a different context"
        if m.get("stale"):
            return " | IGNORE: stale memory"
        return ""

    return "\n".join(
        f"- cause: {m.get('root_cause')} | action: {m.get('action')} | "
        f"{'WORKED' if m.get('worked') else 'FAILED'} | p95 after: {m.get('after', {}).get('p95_ms')}ms"
        f"{note(m)}"
        for m in past[-8:]
    )
