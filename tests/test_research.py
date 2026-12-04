import json
import os
import sys
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
AGENT_DIR = os.path.join(ROOT_DIR, "agent")
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from agent import api, audit, codefix, diagnose as dg, pr_body, research


def test_research_query_builder():
    q_code = research.build_incident_query(
        tb_info={
            "exception": "AttributeError",
            "message": "'NoneType' object has no attribute 'rate'",
        },
        service="checkout",
    )
    assert "Python" in q_code
    assert "AttributeError" in q_code
    assert "fix" in q_code

    q_pool = research.build_incident_query(
        error_class="QueuePool limit reached",
        service="checkout",
        symptom="errors",
    )
    assert "pool exhaustion" in q_pool.lower()


def test_research_fallback_when_api_key_missing(monkeypatch):
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    res = research.research_incident(
        error_class="QueuePool limit reached",
        service="checkout",
        symptom="errors",
        incident_id="inc-res-nokey",
    )
    assert res["status"] == "research unavailable"
    assert res["sources"] == []

    # Diagnose still works cleanly when OLOSTEP_API_KEY is missing
    monkeypatch.setattr(
        dg,
        "collect",
        lambda: {
            "incident_detected": True,
            "error_count": 3,
            "error_class": "QueuePool limit reached",
            "symptom_type": "errors",
            "version_changed": False,
            "last_config_change": {"pool_hold_s": 2},
        },
    )
    ev, d = dg.diagnose(use_memory=False, incident_id="inc-res-nokey")
    assert d["action"] == "scale_pool"
    assert d["research_sources"] == []
    assert d["research_status"] == "research unavailable"


def test_research_fallback_on_timeout_never_leaks_key(monkeypatch):
    secret = "olo_super_secret_key_999"
    monkeypatch.setenv("OLOSTEP_API_KEY", secret)

    def mock_post(self, url, headers=None, json=None):
        raise httpx.TimeoutException("timed out after 8s")

    monkeypatch.setattr(httpx.Client, "post", mock_post)

    res = research.research_incident(
        error_class="slow query",
        service="checkout",
        symptom="latency-only",
        incident_id="inc-res-timeout",
    )
    assert res["status"] == "research unavailable"
    assert res["sources"] == []
    assert "Olostep lookup failed" in res.get("reason", "")
    assert secret not in str(res)

    # Diagnose propagates research_reason without leaking the API key
    monkeypatch.setattr(
        dg,
        "collect",
        lambda: {
            "incident_detected": True,
            "error_count": 0,
            "error_class": "slow query",
            "symptom_type": "latency-only",
            "version_changed": False,
        },
    )
    _, d = dg.diagnose(use_memory=False, incident_id="inc-res-timeout-diag")
    assert d["research_status"] == "research unavailable"
    assert "Olostep lookup failed" in d.get("research_reason", "")
    assert secret not in json.dumps(d)

    entries = audit.get_audit_log(incident_id="inc-res-timeout")
    assert len(entries) >= 1
    assert entries[-1]["event"] == "research_performed"
    assert entries[-1]["details"]["num_sources"] == 0
    assert secret not in json.dumps(entries)


def test_research_olostep_search_scrape_and_cache(monkeypatch, tmp_path):
    secret = "olo_test_token_abc"
    monkeypatch.setenv("OLOSTEP_API_KEY", secret)

    calls = []

    def mock_post(self, url, headers=None, json=None):
        calls.append({"url": url, "headers": headers, "json": json})
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        if url.endswith("/v1/searches"):
            resp.json.return_value = {
                "id": "search_123",
                "result": {
                    "links": [
                        {
                            "title": "SQLAlchemy QueuePool Troubleshooting",
                            "url": "https://docs.sqlalchemy.org/en/20/errors.html#timeout",
                            "description": "Increase pool_size or release connections promptly to fix QueuePool timeouts.",
                        },
                        {
                            "title": "Fixing Connection Pool Exhaustion",
                            "url": "https://example.com/pool-fix",
                            "description": "",  # Triggers /v1/scrapes enrichment
                        },
                        {
                            "title": "Database Pooling Best Practices",
                            "url": "https://example.org/pooling-bp",
                            "description": "Avoid holding DB connections across slow downstream calls.",
                        },
                        {
                            "title": "Fourth Extra Result",
                            "url": "https://example.net/fourth",
                            "description": "Should be truncated to top 3.",
                        },
                    ]
                },
            }
        elif url.endswith("/v1/scrapes"):
            resp.json.return_value = {
                "id": "scrape_456",
                "result": {
                    "markdown_content": "# Pool Fix\nRelease database connections before sleeping or calling external APIs.",
                    "page_metadata": {"title": "Fixing Connection Pool Exhaustion"},
                },
            }
        else:
            raise AssertionError(f"Unexpected Olostep endpoint: {url}")
        return resp

    monkeypatch.setattr(httpx.Client, "post", mock_post)

    res1 = research.research_incident(
        error_class="QueuePool limit reached",
        service="checkout",
        symptom="errors",
        incident_id="inc-res-cached",
    )
    assert res1["status"] == "ok"
    assert res1["cached"] is False
    assert len(res1["sources"]) == 3
    assert res1["sources"][0]["title"] == "SQLAlchemy QueuePool Troubleshooting"
    assert res1["sources"][1]["snippet"].startswith("Release database connections")

    # Verify real endpoints and Authorization header were used
    assert any(c["url"] == "https://api.olostep.com/v1/searches" for c in calls)
    assert any(c["url"] == "https://api.olostep.com/v1/scrapes" for c in calls)
    assert calls[0]["headers"]["Authorization"] == f"Bearer {secret}"

    # Verify cache file created in DATA_DIR
    cache_file = os.path.join(os.environ["DATA_DIR"], "research_cache.json")
    assert os.path.exists(cache_file)

    # Second call with same query must hit cache (no new HTTP calls)
    call_count_before = len(calls)
    res2 = research.research_incident(
        error_class="QueuePool limit reached",
        service="checkout",
        symptom="errors",
        incident_id="inc-res-cached-2",
    )
    assert res2["cached"] is True
    assert len(calls) == call_count_before
    assert res2["sources"] == res1["sources"]

    # Audit log entry check
    aud = audit.get_audit_log(incident_id="inc-res-cached")
    res_events = [e for e in aud if e["event"] == "research_performed"]
    assert len(res_events) == 1
    assert res_events[0]["details"]["query"] == res1["query"]
    assert res_events[0]["details"]["num_sources"] == 3
    assert secret not in json.dumps(res_events[0])


def test_research_olostep_answers_fallback(monkeypatch):
    monkeypatch.setenv("OLOSTEP_API_KEY", "olo_ans_key")

    def mock_post(self, url, headers=None, json=None):
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        if url.endswith("/v1/searches"):
            resp.json.return_value = {"result": {"links": []}}
        elif url.endswith("/v1/answers"):
            resp.json.return_value = {
                "result": {
                    "json_content": json_lib.dumps({
                        "summary": "Check for None before accessing attribute.",
                        "sources": [
                            {
                                "title": "Python AttributeError Docs",
                                "url": "https://docs.python.org/3/library/exceptions.html#AttributeError",
                                "snippet": "Guard optional objects against None before attribute access.",
                            }
                        ],
                    })
                }
            }
        return resp

    import json as json_lib
    monkeypatch.setattr(httpx.Client, "post", mock_post)

    res = research.research_query("Python AttributeError NoneType fix", scrape_missing_snippets=False)
    assert res["status"] == "ok"
    assert len(res["sources"]) == 1
    assert "AttributeError" in res["sources"][0]["title"]


def test_pr_body_report_and_integrations_include_olostep(monkeypatch):
    sources = [
        {
            "title": "Python KeyError Guide",
            "url": "https://docs.python.org/3/library/exceptions.html#KeyError",
            "snippet": "Use dict.get() to safely provide defaults for missing keys.",
        }
    ]
    proposal = {
        "incident_id": "inc-ref-1",
        "summary": "Fix KeyError",
        "diff": "--- a/demo_app/checkout_logic.py\n+++ b/demo_app/checkout_logic.py\n",
        "traceback_info": {"file": "demo_app/checkout_logic.py", "line": 10, "exception": "KeyError"},
        "sandbox_test": {"before": {"passed": False}, "after": {"passed": True}},
        "verification_metrics": {"before": {"p95_ms": 200, "errors": 2}, "after": {"p95_ms": 20, "errors": 0}},
        "research_sources": sources,
    }
    body = pr_body.generate_pr_body(proposal)
    assert "## References" in body
    assert "https://docs.python.org/3/library/exceptions.html#KeyError" in body
    assert "Python KeyError Guide" in body

    report_path = codefix.write_incident_report(
        "inc-ref-1",
        proposal["traceback_info"],
        {"diff": proposal["diff"], "explanation": "Used dict.get()", "model_used": "offline-patcher"},
        proposal["sandbox_test"],
        {"requests": 10, "errors": 0, "p95_ms": 20, "recovered": True},
        {"branch": "fix/inc-ref-1", "committed": True},
        research_sources=sources,
    )
    with open(report_path, "r", encoding="utf-8") as f:
        report_md = f.read()
    assert "## References" in report_md
    assert "https://docs.python.org/3/library/exceptions.html#KeyError" in report_md

    # /api/integrations exposes olostep status chip without leaking key
    client = TestClient(api.app)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    r_off = client.get("/api/integrations").json()
    assert r_off["olostep"]["configured"] is False
    assert "Not configured" in r_off["olostep"]["status"]

    secret = "olo_secret_should_not_leak"
    monkeypatch.setenv("OLOSTEP_API_KEY", secret)
    r_on = client.get("/api/integrations").json()
    assert r_on["olostep"]["configured"] is True
    assert "Configured" in r_on["olostep"]["status"]
    assert secret not in json.dumps(r_on)


def test_markdown_sources_cleaned_deduped_and_formatted(monkeypatch):
    long_snippet = (
        "## Heading\n"
        "* Use `dict.get()` with [safe defaults](https://docs.python.org/3/) and **guard** (`None`) "
        "before accessing attributes across all checkout calculation paths and helper routines!"
    )
    raw_sources = [
        {
            "title": "Insecure HTTP Source",
            "url": "http://insecure.example.com/page",
            "snippet": "Should be dropped because not https.",
        },
        {
            "title": "Invalid URL",
            "url": "NOT_FOUND",
            "snippet": "Should be dropped.",
        },
        {
            "title": "* [Python AttributeError Guide](https://docs.python.org/3/library/exceptions.html)",
            "url": "https://docs.python.org/3/library/exceptions.html",
            "snippet": long_snippet,
        },
        {
            "title": "## Duplicate Domain Entry",
            "url": "https://www.docs.python.org/3/tutorial/errors.html",
            "snippet": "Should be de-duplicated by domain.",
        },
        {
            "title": "**Fixing** `NoneType` Errors",
            "url": "https://realpython.com/null-in-python/",
            "snippet": "### Check `None`\nAlways check `if x is None:` before `[attr]` (access).",
        },
        {
            "title": "SQLAlchemy Pool Tips",
            "url": "https://docs.sqlalchemy.org/en/20/core/pooling.html",
            "snippet": "* Release connections promptly.",
        },
        {
            "title": "Fourth Valid Domain",
            "url": "https://stackoverflow.com/questions/12345",
            "snippet": "Should be cut because top 3 only.",
        },
    ]

    cleaned = research.normalize_sources(raw_sources)
    assert len(cleaned) == 3
    assert [s["url"] for s in cleaned] == [
        "https://docs.python.org/3/library/exceptions.html",
        "https://realpython.com/null-in-python/",
        "https://docs.sqlalchemy.org/en/20/core/pooling.html",
    ]

    first = cleaned[0]
    assert first["title"] == "Python AttributeError Guide"
    assert len(first["snippet"]) <= 140
    assert first["snippet"].endswith("…")
    for bad in ("#", "*", "[", "]", "(", ")", "`", "\n", "\r"):
        assert bad not in first["title"]
        assert bad not in first["snippet"]

    second = cleaned[1]
    assert second["title"] == "Fixing NoneType Errors"
    assert second["snippet"] == "Check None Always check if x is None: before attr access."
    for bad in ("#", "*", "[", "]", "(", ")", "`", "\n", "\r"):
        assert bad not in second["title"]
        assert bad not in second["snippet"]

    # PR body & incident report use clean "- [Title](url) - snippet" format
    proposal = {
        "incident_id": "inc-md-clean",
        "summary": "Fix AttributeError",
        "diff": "--- a/demo_app/checkout_logic.py\n+++ b/demo_app/checkout_logic.py\n",
        "traceback_info": {"file": "demo_app/checkout_logic.py", "line": 37, "exception": "AttributeError"},
        "sandbox_test": {"before": {"passed": False}, "after": {"passed": True}},
        "verification_metrics": {"before": {"p95_ms": 200, "errors": 2}, "after": {"p95_ms": 20, "errors": 0}},
        "research_sources": raw_sources,
    }
    body = pr_body.generate_pr_body(proposal)
    refs_section = body.split("## References\n", 1)[1].split("\n\n## ", 1)[0]
    assert f"- [{first['title']}]({first['url']}) - {first['snippet']}" in refs_section
    assert f"- [{second['title']}]({second['url']}) - {second['snippet']}" in refs_section
    assert "insecure.example.com" not in refs_section
    assert "stackoverflow.com" not in refs_section
    assert "## Heading" not in refs_section

    report_path = codefix.write_incident_report(
        "inc-md-clean",
        proposal["traceback_info"],
        {"diff": proposal["diff"], "explanation": "Added None guard", "model_used": "offline-patcher"},
        proposal["sandbox_test"],
        {"requests": 10, "errors": 0, "p95_ms": 20, "recovered": True},
        {"branch": "fix/inc-md-clean", "committed": True},
        research_sources=raw_sources,
    )
    with open(report_path, "r", encoding="utf-8") as f:
        report_md = f.read()
    report_refs = report_md.split("## References\n", 1)[1].split("\n\n## ", 1)[0]
    assert f"- [{first['title']}]({first['url']}) - {first['snippet']}" in report_refs
    assert "insecure.example.com" not in report_refs

    # Stale cache entries with markdown are also cleaned when read by research_query
    cache_path = os.path.join(os.environ["DATA_DIR"], "research_cache.json")
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump({
            "stale markdown query": {
                "status": "ok",
                "query": "stale markdown query",
                "sources": raw_sources,
            }
        }, f)
    cached_res = research.research_query("stale markdown query", cache_path=cache_path)
    assert len(cached_res["sources"]) == 3
    assert cached_res["sources"][0]["title"] == "Python AttributeError Guide"
    assert "#" not in cached_res["sources"][0]["snippet"]


def test_generic_or_short_source_title_derived_from_url_slug():
    raw = [
        {
            "title": "node-postgres",
            "url": "https://node-postgres.com/features/pooling",
            "snippet": "Use a connection pool instead of opening a new client per request.",
        },
        {
            "title": "GitHub",
            "url": "https://github.com/sqlalchemy/sqlalchemy/discussions/8821",
            "snippet": "Discussion on QueuePool timeout configuration under load.",
        },
        {
            "title": "Docs",
            "url": "https://docs.python.org/3/library/exceptions.html",
            "snippet": "Built-in exception hierarchy reference.",
        },
        {
            "title": "Handling AttributeError Safely in Python",
            "url": "https://realpython.com/python-exceptions/",
            "snippet": "Detailed guide on exception handling.",
        },
    ]

    cleaned = research.normalize_sources(raw, limit=4)
    assert len(cleaned) == 4
    assert cleaned[0]["title"] == "Pooling | node-postgres"
    assert cleaned[1]["title"] != "GitHub"
    assert "8821" in cleaned[1]["title"]
    assert "github" in cleaned[1]["title"].lower()
    assert cleaned[2]["title"] != "Docs"
    assert "Exceptions" in cleaned[2]["title"]
    # Already-descriptive title (>= 12 chars and not site name) is preserved
    assert cleaned[3]["title"] == "Handling AttributeError Safely in Python"
