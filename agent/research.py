import json
import os
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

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


SNIPPET_MAX_LEN = 140
TITLE_MAX_LEN = 120


def _clean_markdown_text(text: Any) -> str:
    """Strip markdown syntax (#, *, [], (), backticks, links, newlines) into plain text."""
    if not text:
        return ""
    s = str(text)
    # Replace markdown images/links with their visible label before stripping brackets/parens
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", s)
    # Strip leading list/blockquote markers at line starts
    s = re.sub(r"(?m)^\s*(?:[-+>]+|\d+\.)\s+", "", s)
    # Replace newlines and tabs with spaces so adjacent lines don't merge words
    s = re.sub(r"[\r\n\t]+", " ", s)
    # Strip remaining #, *, [], (), and backticks
    s = re.sub(r"[#*\[\]()\`]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _truncate_text(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + "…"


def _one_line_snippet(text: Any, max_len: int = SNIPPET_MAX_LEN) -> str:
    """Normalize text into a clean single-line plain-text snippet."""
    cleaned = _clean_markdown_text(text)
    if not cleaned:
        return ""
    return _truncate_text(cleaned, max_len)


def _clean_url(raw_url: Any) -> str:
    """Extract and validate a plain https URL; return '' if invalid."""
    if not raw_url:
        return ""
    s = str(raw_url).strip()
    m = re.search(r"\[[^\]]*\]\((https://[^)\s]+)\)", s, flags=re.IGNORECASE)
    if m:
        s = m.group(1).strip()
    elif s.startswith("<") and s.endswith(">"):
        s = s[1:-1].strip()
    if not s or any(ch.isspace() for ch in s) or any(ch in s for ch in "*[]`\r\n"):
        return ""
    parsed = urlparse(s)
    if parsed.scheme.lower() != "https" or not parsed.netloc or not parsed.hostname:
        return ""
    if "." not in parsed.hostname:
        return ""
    return s


def _extract_domain(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _site_name_from_domain(domain: str) -> str:
    """Extract the readable site name from a domain (e.g. 'node-postgres.com' -> 'node-postgres')."""
    if not domain:
        return ""
    parts = [p for p in domain.split(".") if p]
    if len(parts) >= 2:
        # Handle multi-part TLDs like co.uk / com.au or standard single TLD
        if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "io") and len(parts[-1]) == 2:
            core = parts[-3]
        else:
            core = parts[-2]
    else:
        core = parts[0]
    return core


def _is_generic_or_short_title(title: str, domain: str) -> bool:
    """Return True if title is missing, under 12 chars, or just the site name."""
    t = (title or "").strip()
    if len(t) < 12:
        return True
    if not domain:
        return False

    norm_title = re.sub(r"[^a-z0-9]+", "", t.lower())
    site_name = _site_name_from_domain(domain)
    domain_no_tld = domain.rsplit(".", 1)[0] if "." in domain else domain
    candidates = {
        re.sub(r"[^a-z0-9]+", "", domain.lower()),
        re.sub(r"[^a-z0-9]+", "", domain_no_tld.lower()),
        re.sub(r"[^a-z0-9]+", "", site_name.lower()),
    }
    return norm_title in candidates


def _format_slug_segment(seg: str) -> str:
    cleaned = re.sub(r"\.(html?|md|php|aspx?|jsp)$", "", seg, flags=re.IGNORECASE)
    words = [w for w in re.split(r"[-_]+", cleaned) if w]
    formatted = []
    for w in words:
        if w.isupper() and len(w) >= 2:
            formatted.append(w)
        else:
            formatted.append(w.capitalize())
    return " ".join(formatted)


def _derive_title_from_url(url: str, domain: str) -> str:
    """Derive a descriptive plain-text page title from the URL slug (e.g. 'Pooling | node-postgres')."""
    parsed = urlparse(url)
    segments = [s for s in parsed.path.split("/") if s]
    # Drop trailing version-only or generic index segments if richer slug exists
    while len(segments) > 1 and segments[-1].lower() in ("index.html", "index.htm", "index"):
        segments.pop()

    slug_text = ""
    if segments:
        last = segments[-1]
        if last.isdigit() and len(segments) >= 2:
            slug_text = f"{_format_slug_segment(segments[-2])} {last}".strip()
        else:
            slug_text = _format_slug_segment(last)
            if not slug_text and len(segments) >= 2:
                slug_text = _format_slug_segment(segments[-2])

    if not slug_text and parsed.fragment:
        slug_text = _format_slug_segment(parsed.fragment)

    site_label = domain.rsplit(".", 1)[0] if "." in domain else domain
    # Prefer concise brand label when domain is simple (e.g. node-postgres.com -> node-postgres)
    if site_label.startswith(("docs.", "en.", "www.")):
        site_label = _site_name_from_domain(domain) or site_label

    if slug_text and site_label:
        return _truncate_text(f"{slug_text} | {site_label}", TITLE_MAX_LEN)
    if slug_text:
        return _truncate_text(slug_text, TITLE_MAX_LEN)
    return domain or url


def normalize_source(src: Any) -> Optional[Dict[str, str]]:
    """
    Normalize a single source entry into {"title", "url", "snippet"}.
    Returns None if the source does not have a valid https URL.
    """
    if isinstance(src, str):
        raw_str = src.strip()
        m = re.search(r"\[([^\]]*)\]\((https://[^)\s]+)\)", raw_str, flags=re.IGNORECASE)
        if m:
            src = {"title": m.group(1), "url": m.group(2), "snippet": ""}
        else:
            src = {"title": "", "url": raw_str, "snippet": ""}
    if not isinstance(src, dict):
        return None

    url = _clean_url(src.get("url"))
    if not url:
        return None

    domain = _extract_domain(url)
    title = _one_line_snippet(src.get("title") or "", max_len=TITLE_MAX_LEN)
    if _is_generic_or_short_title(title, domain):
        derived = _derive_title_from_url(url, domain)
        title = derived or title or domain or url

    raw_snippet = src.get("snippet")
    if raw_snippet is None:
        raw_snippet = src.get("description")
    snippet = _one_line_snippet(raw_snippet or "", max_len=SNIPPET_MAX_LEN)

    return {"title": title, "url": url, "snippet": snippet}


def normalize_sources(sources: Any, limit: int = 3) -> List[Dict[str, str]]:
    """
    Normalize sources, drop entries without valid https URLs,
    de-duplicate by domain, and keep at most `limit` items.
    """
    if not isinstance(sources, list):
        return []
    cleaned: List[Dict[str, str]] = []
    seen_domains = set()
    for item in sources:
        norm = normalize_source(item)
        if not norm:
            continue
        domain = _extract_domain(norm["url"])
        if domain in seen_domains:
            continue
        seen_domains.add(domain)
        cleaned.append(norm)
        if len(cleaned) >= limit:
            break
    return cleaned


def format_sources_markdown(sources: Any, limit: int = 3) -> str:
    """Format normalized sources as a clean markdown list of '- [Title](url) - snippet'."""
    clean_sources = normalize_sources(sources, limit=limit)
    if not clean_sources:
        return "- No external research sources consulted (research unavailable)."
    lines = []
    for s in clean_sources:
        line = f"- [{s['title']}]({s['url']})"
        if s.get("snippet"):
            line += f" - {s['snippet']}"
        lines.append(line)
    return "\n".join(lines)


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
    raw_sources: List[Dict[str, str]] = []
    for item in links:
        if not isinstance(item, dict):
            continue
        raw_sources.append({
            "title": item.get("title") or "",
            "url": item.get("url") or "",
            "snippet": item.get("description") or item.get("snippet") or "",
        })
    return normalize_sources(raw_sources, limit=3)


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
            summary = _one_line_snippet(parsed.get("summary") or "", max_len=SNIPPET_MAX_LEN)
            for s in parsed.get("sources") or []:
                if isinstance(s, dict) and s.get("url") and s.get("url") != "NOT_FOUND":
                    sources.append({
                        "title": s.get("title") or "",
                        "url": str(s["url"]).strip(),
                        "snippet": s.get("snippet") or summary,
                    })
        except Exception:
            pass

    if not sources:
        for s in result.get("sources") or []:
            if isinstance(s, dict) and s.get("url"):
                sources.append({
                    "title": s.get("title") or "",
                    "url": str(s["url"]).strip(),
                    "snippet": s.get("snippet") or summary,
                })
            elif isinstance(s, str) and s.strip():
                sources.append({
                    "title": "",
                    "url": s.strip(),
                    "snippet": summary or "Referenced by Olostep Answers",
                })

    return {"summary": summary, "sources": normalize_sources(sources, limit=3)}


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
    title = _one_line_snippet(meta.get("title") or url_to_scrape, max_len=TITLE_MAX_LEN)
    # Pick first meaningful non-heading line for a one-line snippet
    snippet = ""
    for line in md.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        clean = _clean_markdown_text(stripped)
        if len(clean) >= 20:
            snippet = _one_line_snippet(clean, max_len=SNIPPET_MAX_LEN)
            break
    if not snippet:
        snippet = _one_line_snippet(md, max_len=SNIPPET_MAX_LEN)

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

    # Check cache first (always normalize on read in case older entries contain raw markdown)
    cache = _load_cache(cache_path)
    if normalized_query in cache and isinstance(cache[normalized_query], dict):
        cached_entry = cache[normalized_query]
        sources = normalize_sources(cached_entry.get("sources") or [], limit=3)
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

        top_sources = normalize_sources(sources, limit=3)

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
