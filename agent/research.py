import json
import os
import re
import time
from typing import Any, Dict, List, Optional

import httpx

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLOSTEP_BASE_URL = "https://api.olostep.com/v1"
DEFAULT_TIMEOUT = 8.0


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def get_cache_path(cache_path: Optional[str] = None) -> str:
    if cache_path:
        return cache_path
    return os.path.join(get_data_dir(), "research_cache.json")


def is_configured() -> bool:
    """Return True if OLOSTEP_API_KEY is set and non-empty."""
    return bool((os.environ.get("OLOSTEP_API_KEY") or "").strip())


def _get_api_key() -> str:
    return (os.environ.get("OLOSTEP_API_KEY") or "").strip()


def _headers(api_key: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _one_line_snippet(text: str, max_len: int = 180) -> str:
    """Normalize text into a clean single-line snippet."""
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1].rstrip() + "…"


def _load_cache(cache_path: Optional[str] = None) -> Dict[str, Any]:
    path = get_cache_path(cache_path)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_cache(cache: Dict[str, Any], cache_path: Optional[str] = None) -> None:
    path = get_cache_path(cache_path)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2)


def build_incident_query(
    error_class: Optional[str] = None,
    service: Optional[str] = None,
    symptom: Optional[str] = None,
    evidence: Optional[Dict[str, Any]] = None,
    tb_info: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Build a concise web search query from error class, service, and symptom.
    Examples:
      - "Python AttributeError 'NoneType' object has no attribute dict lookup fix"
      - "database connection pool exhaustion fix"
    """
    ev = evidence or {}
    tb = tb_info or {}

    if tb or ev.get("has_code_bug"):
        exc = tb.get("exception") or ev.get("code_exception") or error_class or "Exception"
        msg = tb.get("message") or ""
        parts = ["Python", str(exc)]
        if msg:
            parts.append(str(msg))
        if service and service != "checkout":
            parts.append(str(service))
        parts.append("fix")
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    err = error_class or ev.get("error_class") or ""
    sym = symptom or ev.get("symptom_type") or ""
    svc = service or "checkout"

    if "QueuePool" in str(err) or "pool" in str(err).lower():
        return "database connection pool exhaustion fix"
    if "slow query" in str(err).lower():
        return f"database slow query missing index {svc} fix"
    if "cache" in str(err).lower():
        return f"cache disabled database latency spike {svc} fix"
    if "memory" in str(err).lower() or sym == "creeping-latency":
        return f"service memory leak creeping latency {svc} fix"
    if "payment-gateway" in str(err).lower() or "timeout" in str(err).lower():
        return f"downstream payment-gateway timeout circuit breaker fix"
    if "NullReference" in str(err) or ev.get("version_changed"):
        return f"NullReference bad deploy rollback {svc} fix"

    parts = [p for p in [err if err != "none" else "", svc, sym if sym != "normal" else "", "fix"] if p]
    if not parts:
        return "service incident latency error troubleshooting fix"
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def search_olostep(
    query: str,
    limit: int = 5,
    timeout: float = DEFAULT_TIMEOUT,
) -> List[Dict[str, str]]:
    """
    Call Olostep Search endpoint: POST https://api.olostep.com/v1/searches.
    Returns normalized list of source dicts: [{"title", "url", "snippet"}].
    """
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("OLOSTEP_API_KEY not configured")

    url = f"{OLOSTEP_BASE_URL}/searches"
    payload = {"query": query, "limit": max(1, min(int(limit), 25))}
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=_headers(api_key), json=payload)
        resp.raise_for_status()
        data = resp.json()

    links = (data.get("result") or {}).get("links") or []
    sources: List[Dict[str, str]] = []
    for item in links:
        if not isinstance(item, dict):
            continue
        item_url = (item.get("url") or "").strip()
        if not item_url:
            continue
        title = _one_line_snippet(item.get("title") or item_url, max_len=120)
        snippet = _one_line_snippet(item.get("description") or item.get("snippet") or "", max_len=180)
        sources.append({"title": title, "url": item_url, "snippet": snippet})
        if len(sources) >= 3:
            break
    return sources


def answers_olostep(
    task: str,
    timeout: float = DEFAULT_TIMEOUT,
) -> Dict[str, Any]:
    """
    Call Olostep Answers endpoint: POST https://api.olostep.com/v1/answers.
    Returns parsed answer summary and normalized sources list.
    """
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("OLOSTEP_API_KEY not configured")

    url = f"{OLOSTEP_BASE_URL}/answers"
    payload = {
        "task": task,
        "json_format": {
            "summary": "",
            "sources": [{"title": "", "url": "", "snippet": ""}],
        },
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=_headers(api_key), json=payload)
        resp.raise_for_status()
        data = resp.json()

    result = data.get("result") or {}
    sources: List[Dict[str, str]] = []
    summary = ""

    raw_json = result.get("json_content")
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            parsed = json.loads(raw_json)
            summary = _one_line_snippet(parsed.get("summary") or "", max_len=180)
            for s in parsed.get("sources") or []:
                if isinstance(s, dict) and s.get("url") and s.get("url") != "NOT_FOUND":
                    sources.append({
                        "title": _one_line_snippet(s.get("title") or s["url"], max_len=120),
                        "url": str(s["url"]).strip(),
                        "snippet": _one_line_snippet(s.get("snippet") or summary, max_len=180),
                    })
        except Exception:
            pass

    if not sources:
        for s in result.get("sources") or []:
            if isinstance(s, dict) and s.get("url"):
                sources.append({
                    "title": _one_line_snippet(s.get("title") or s["url"], max_len=120),
                    "url": str(s["url"]).strip(),
                    "snippet": summary or _one_line_snippet(s.get("title") or "", max_len=180),
                })
            elif isinstance(s, str) and s.strip():
                sources.append({
                    "title": s.strip(),
                    "url": s.strip(),
                    "snippet": summary or "Referenced by Olostep Answers",
                })

    return {"summary": summary, "sources": sources[:3]}


def scrape_url(
    url_to_scrape: str,
    timeout: float = DEFAULT_TIMEOUT,
) -> Dict[str, Any]:
    """
    Call Olostep Scrapes endpoint: POST https://api.olostep.com/v1/scrapes.
    Returns {"title", "url", "markdown_content", "snippet"}.
    """
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("OLOSTEP_API_KEY not configured")

    url = f"{OLOSTEP_BASE_URL}/scrapes"
    payload = {
        "url_to_scrape": url_to_scrape,
        "formats": ["markdown"],
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(url, headers=_headers(api_key), json=payload)
        resp.raise_for_status()
        data = resp.json()

    result = data.get("result") or {}
    md = result.get("markdown_content") or result.get("text_content") or ""
    meta = result.get("page_metadata") or {}
    title = _one_line_snippet(meta.get("title") or url_to_scrape, max_len=120)
    # Pick first meaningful non-heading line for a one-line snippet
    snippet = ""
    for line in md.splitlines():
        clean = line.strip().lstrip("#").strip()
        if len(clean) >= 20:
            snippet = _one_line_snippet(clean, max_len=180)
            break
    if not snippet:
        snippet = _one_line_snippet(md, max_len=180)

    return {
        "title": title,
        "url": url_to_scrape,
        "markdown_content": md,
        "snippet": snippet,
    }


def research_query(
    query: str,
    cache_path: Optional[str] = None,
    timeout: float = DEFAULT_TIMEOUT,
    scrape_missing_snippets: bool = True,
) -> Dict[str, Any]:
    """
    Execute Olostep research for a query with caching in data/research_cache.json.
    Returns top 3 sources: [{"title", "url", "snippet"}].
    Falls back cleanly to status="research unavailable" if OLOSTEP_API_KEY is missing or request fails.
    """
    normalized_query = re.sub(r"\s+", " ", (query or "").strip())
    if not normalized_query:
        return {
            "status": "research unavailable",
            "reason": "empty query",
            "query": "",
            "sources": [],
            "cached": False,
        }

    # Check cache first
    cache = _load_cache(cache_path)
    if normalized_query in cache and isinstance(cache[normalized_query], dict):
        cached_entry = cache[normalized_query]
        sources = (cached_entry.get("sources") or [])[:3]
        return {
            "status": cached_entry.get("status", "ok"),
            "query": normalized_query,
            "sources": sources,
            "cached": True,
        }

    if not is_configured():
        return {
            "status": "research unavailable",
            "reason": "OLOSTEP_API_KEY not configured",
            "query": normalized_query,
            "sources": [],
            "cached": False,
        }

    try:
        sources = search_olostep(normalized_query, limit=5, timeout=timeout)
        if not sources:
            ans = answers_olostep(
                f"Provide concise troubleshooting fix references for: {normalized_query}",
                timeout=timeout,
            )
            sources = ans.get("sources") or []

        # Optionally enrich missing snippets via /v1/scrapes
        if scrape_missing_snippets and sources:
            for src in sources:
                if not src.get("snippet") and src.get("url"):
                    try:
                        scraped = scrape_url(src["url"], timeout=timeout)
                        if scraped.get("snippet"):
                            src["snippet"] = scraped["snippet"]
                    except Exception:
                        pass

        top_sources = [
            {
                "title": _one_line_snippet(s.get("title") or s.get("url") or "Reference", max_len=120),
                "url": str(s.get("url") or "").strip(),
                "snippet": _one_line_snippet(s.get("snippet") or s.get("title") or "", max_len=180),
            }
            for s in sources[:3]
            if s.get("url")
        ]

        entry = {
            "status": "ok" if top_sources else "no_results",
            "query": normalized_query,
            "sources": top_sources,
            "ts": time.time(),
        }
        cache[normalized_query] = entry
        _save_cache(cache, cache_path)

        return {
            "status": entry["status"],
            "query": normalized_query,
            "sources": top_sources,
            "cached": False,
        }
    except Exception as exc:
        # Never expose API key in errors
        err_msg = type(exc).__name__
        return {
            "status": "research unavailable",
            "reason": f"Olostep lookup failed ({err_msg})",
            "query": normalized_query,
            "sources": [],
            "cached": False,
        }


def research_incident(
    error_class: Optional[str] = None,
    service: Optional[str] = None,
    symptom: Optional[str] = None,
    evidence: Optional[Dict[str, Any]] = None,
    tb_info: Optional[Dict[str, Any]] = None,
    incident_id: Optional[str] = None,
    cache_path: Optional[str] = None,
    timeout: float = DEFAULT_TIMEOUT,
    record_audit: bool = True,
) -> Dict[str, Any]:
    """
    Build query from incident metadata, run Olostep research (or fallback),
    and write a 'research_performed' audit event (without secrets).
    """
    query = build_incident_query(
        error_class=error_class,
        service=service,
        symptom=symptom,
        evidence=evidence,
        tb_info=tb_info,
    )
    res = research_query(query, cache_path=cache_path, timeout=timeout)
    if record_audit:
        try:
            import sys
            audit = sys.modules.get("agent.audit") or sys.modules.get("audit")
            if audit is None:
                try:
                    from agent import audit
                except ImportError:
                    import audit
            audit.record_audit_event(
                "research_performed",
                incident_id=incident_id,
                actor="agent:research",
                details={
                    "query": res.get("query", query),
                    "num_sources": len(res.get("sources") or []),
                    "status": res.get("status"),
                    "cached": bool(res.get("cached")),
                },
            )
        except Exception:
            pass
    return res
