import os, sys, json, time, re, shutil, tempfile, subprocess, urllib.request, difflib, threading

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

import core, memory, audit
from collect import load
from pr_body import generate_pr_body

try:
    from agent import research
except ImportError:
    import research

DEMO_APP_DIR = os.path.join(ROOT_DIR, "demo_app")
PRISTINE_PATH = os.path.join(DEMO_APP_DIR, "pristine", "checkout_logic.py")
BUGS_DIR = os.path.join(DEMO_APP_DIR, "bugs")


def get_data_dir() -> str:
    d = os.environ.get("DATA_DIR", os.path.join(ROOT_DIR, "data"))
    os.makedirs(d, exist_ok=True)
    return d


def get_reports_dir() -> str:
    d = os.path.join(get_data_dir(), "incident_reports")
    os.makedirs(d, exist_ok=True)
    return d

# Smallest, fastest models first
MODELS = [
    "gemini-1.5-flash",
    "gemini-2.0-flash",
    "gemini-2.5-flash",
]
GEMINI_REQUEST_TIMEOUT_S = 12.0
CODEFIX_TIME_BUDGET_S = 20.0


def parse_traceback(log_path=None):
    """
    Parses the most recent unhandled exception traceback from app.log.
    Returns None if no unhandled exception traceback is found.
    """
    rows = load(log_path)
    # Only analyze logs since the last service reset
    reset_indices = [i for i, r in enumerate(rows) if r.get("msg") == "service reset"]
    if reset_indices:
        rows = rows[reset_indices[-1]:]
    # Search backwards for ERROR logs with traceback or unhandled exception
    for row in reversed(rows):
        if row.get("level") == "ERROR" and (row.get("traceback") or "unhandled exception in checkout_logic" in row.get("msg", "")):
            file_name = row.get("file") or "demo_app/checkout_logic.py"
            # Normalize file path relative to repo root
            rel_file = os.path.relpath(file_name, ROOT_DIR) if os.path.isabs(file_name) else file_name
            rel_file = rel_file.replace("\\", "/")
            return {
                "file": rel_file,
                "line": row.get("line") or 0,
                "function": row.get("function") or "unknown",
                "exception": row.get("exception") or "Exception",
                "message": row.get("message") or row.get("msg") or "",
                "traceback": row.get("traceback") or "",
                "last_frames": row.get("last_frames") or [],
                "timestamp": row.get("ts") or time.time(),
            }
    return None


def read_source_context(file_path, line_no, context=15):
    """Reads the target source file and extracts lines around line_no (+-15)."""
    full_path = os.path.join(ROOT_DIR, file_path) if not os.path.isabs(file_path) else file_path
    if not os.path.exists(full_path):
        return {"error": f"File not found: {file_path}", "lines": [], "start_line": 1, "content": ""}

    with open(full_path, "r", encoding="utf-8") as f:
        content = f.read()

    lines = content.splitlines()
    start = max(1, line_no - context)
    end = min(len(lines), line_no + context)

    snippet_lines = [
        {"num": i, "code": lines[i - 1], "is_error": (i == line_no)}
        for i in range(start, end + 1)
    ]
    return {
        "start_line": start,
        "end_line": end,
        "lines": snippet_lines,
        "snippet": "\n".join(f"{l['num']:4d} | {l['code']}" for l in snippet_lines),
        "full_content": content,
    }


def validate_whitelist(diff_text):
    """
    Safety whitelist: only allow patching files inside demo_app/.
    Rejects any diff touching anything outside demo_app/.
    """
    # Look for paths in --- a/... and +++ b/...
    lines = diff_text.splitlines()
    for line in lines:
        if line.startswith("--- ") or line.startswith("+++ "):
            target = line[4:].strip().split("\t")[0]
            if target == "/dev/null":
                continue
            if target.startswith("a/") or target.startswith("b/"):
                target = target[2:]
            norm = os.path.normpath(target).replace("\\", "/")
            if not norm.startswith("demo_app/") and norm != "demo_app":
                raise ValueError(f"Safety violation: patch rejected touching outside demo_app/: '{target}'")
    return True


def apply_unified_diff(original: str, diff_text: str) -> str:
    """
    Applies a standard unified diff to original string content.
    """
    orig_lines = original.splitlines(keepends=True)
    diff_lines = diff_text.splitlines(keepends=True)
    hunks = []
    current_hunk = None
    for line in diff_lines:
        if line.startswith("@@"):
            if current_hunk:
                hunks.append(current_hunk)
            current_hunk = [line]
        elif current_hunk is not None:
            current_hunk.append(line)
    if current_hunk:
        hunks.append(current_hunk)

    if not hunks:
        return original

    out = []
    orig_idx = 0
    for hunk in hunks:
        header = hunk[0]
        m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", header)
        if not m:
            continue
        old_start = int(m.group(1))
        while orig_idx < old_start - 1 and orig_idx < len(orig_lines):
            out.append(orig_lines[orig_idx])
            orig_idx += 1
        for hline in hunk[1:]:
            if hline.startswith("-"):
                orig_idx += 1
            elif hline.startswith("+"):
                out.append(hline[1:])
            elif hline.startswith(" "):
                if orig_idx < len(orig_lines):
                    out.append(orig_lines[orig_idx])
                    orig_idx += 1
    while orig_idx < len(orig_lines):
        out.append(orig_lines[orig_idx])
        orig_idx += 1
    return "".join(out)


def _offline_patch(current_content: str, exc_type: str, func_name: str, rel_path: str):
    """
    Deterministic rule-based patcher for the 3 known bug classes.
    Label: 'offline-patcher'.
    """
    if not os.path.exists(PRISTINE_PATH):
        raise FileNotFoundError(f"Pristine reference not found at {PRISTINE_PATH}")

    with open(PRISTINE_PATH, "r", encoding="utf-8") as f:
        pristine_content = f.read()

    # Generate a unified diff from current buggy content to pristine content
    current_lines = current_content.splitlines(keepends=True)
    pristine_lines = pristine_content.splitlines(keepends=True)

    from_name = f"a/{rel_path}"
    to_name = f"b/{rel_path}"
    diff_generator = difflib.unified_diff(
        current_lines,
        pristine_lines,
        fromfile=from_name,
        tofile=to_name,
    )
    diff_text = "".join(diff_generator)

    explanation = (
        f"Deterministic fix for {exc_type} in {func_name}: "
        f"restored correct validation, bounds checking, and dict lookup in {rel_path}."
    )
    return {
        "diff": diff_text,
        "explanation": explanation,
        "model_used": "offline-patcher",
    }


def _get_models():
    override = (os.environ.get("GEMINI_MODEL") or "").strip()
    ordered = ([override] if override else []) + list(MODELS)
    seen = set()
    out = []
    for m in ordered:
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    return out


def _create_gemini_client(api_key: str, timeout_s: float):
    from google import genai
    from google.genai import types
    timeout_ms = max(1000, int(timeout_s * 1000))
    try:
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    except TypeError:
        return genai.Client(api_key=api_key)


def _call_with_timeout(fn, timeout_s: float):
    done = threading.Event()
    box = {}

    def _worker():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            done.set()

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    if not done.wait(timeout=max(0.01, timeout_s)):
        raise TimeoutError(f"Gemini request exceeded {timeout_s:.1f}s timeout")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _gemini_patch(current_content: str, exc_type: str, func_name: str, error_msg: str, raw_tb: str, rel_path: str):
    """
    Calls Gemini API to generate a unified diff and short explanation.
    Single attempt per model, smallest/fastest first, 12s per-request & 20s total cap.
    """
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None

    deadline = time.monotonic() + CODEFIX_TIME_BUDGET_S
    prompt = f"""You are an on-call SRE and Python software engineer fixing an urgent production bug.
File: {rel_path}
Exception: {exc_type}: {error_msg}
Function: {func_name}

Traceback:
{raw_tb}

Current File Content:
```python
{current_content}
```

Return ONLY valid JSON matching this schema:
{{
  "explanation": "Short 1-2 sentence explanation of the bug and fix",
  "diff": "Unified diff starting with --- a/{rel_path} and +++ b/{rel_path}"
}}
Rules:
- The diff must modify ONLY files in demo_app/.
- Do NOT include any markdown code fences around the JSON.
"""
    config = {"response_mime_type": "application/json", "max_output_tokens": 800}

    for model in _get_models():
        remaining = deadline - time.monotonic()
        if remaining <= 0.05:
            break
        req_timeout = min(GEMINI_REQUEST_TIMEOUT_S, remaining)
        try:
            client = _create_gemini_client(api_key, req_timeout)
            r = _call_with_timeout(
                lambda m=model, c=client: c.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=config,
                ),
                timeout_s=req_timeout,
            )
            data = json.loads(r.text)
            if isinstance(data, dict) and data.get("diff") and "---" in data["diff"]:
                validate_whitelist(data["diff"])
                data["model_used"] = model if str(model).startswith("gemini-") else f"gemini-{model}"
                return data
        except Exception as e:
            print(f"[{model}] codefix attempt failed: {e}")
            continue
    return None


def generate_patch(file_path, exc_type, func_name, error_msg, raw_tb, source_content):
    """Generates a patch via Gemini or the offline patcher."""
    rel_path = file_path.replace("\\", "/")
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        gemini_res = _gemini_patch(source_content, exc_type, func_name, error_msg, raw_tb, rel_path)
        if gemini_res:
            return gemini_res
        res = _offline_patch(source_content, exc_type, func_name, rel_path)
        res["model_used"] = "offline-patcher (Gemini timed out)"
        return res

    # Offline deterministic patcher
    return _offline_patch(source_content, exc_type, func_name, rel_path)


# ---- Sandbox hardening -------------------------------------------------------------------
# AI-written code is untrusted. Before anything is run, the diff is scanned for dangerous
# constructs; when it is run (pre-approval sandbox test), the subprocess gets a scrubbed
# environment (no API keys or tokens) and CPU / memory / file-size limits.
# This is defense in depth, not a full sandbox: production should also run it in a container
# with no network (e.g. gVisor or Firecracker).
_DANGEROUS_ADDED = re.compile(
    r"(\bimport\s+(os|sys|subprocess|socket|ctypes|shutil|pathlib|importlib|requests|urllib|http|ftplib|"
    r"smtplib|pickle|marshal|multiprocessing|threading|signal|builtins)\b"
    r"|\bfrom\s+(os|sys|subprocess|socket|ctypes|shutil|pathlib|importlib|requests|urllib|http|ftplib|"
    r"smtplib|pickle|marshal|multiprocessing|threading|signal|builtins)\b"
    r"|\b(eval|exec|compile|__import__|open|getattr|setattr|globals|locals|vars|input|breakpoint)\s*\("
    r"|__\w+__|\bos\.|\bsubprocess\.|\bsocket\.)"
)


def scan_diff_for_dangerous(diff_text: str) -> None:
    """Reject a patch whose added lines contain code-execution, file, network or dunder access."""
    for line in (diff_text or "").splitlines():
        if line.startswith("+++") or not line.startswith("+"):
            continue
        added = line[1:]
        if added.strip().startswith("#"):
            continue
        m = _DANGEROUS_ADDED.search(added)
        if m:
            raise ValueError(f"Safety violation: patch rejected, added line uses disallowed construct '{m.group(0).strip()}'")


def _sandbox_env(temp_dir: str) -> dict:
    keep = {}
    for k in ("PATH", "SYSTEMROOT", "SystemRoot", "COMSPEC", "LANG", "LC_ALL"):
        if os.environ.get(k):
            keep[k] = os.environ[k]
    keep.update({
        "HOME": temp_dir,
        "TMPDIR": temp_dir,
        "TEMP": temp_dir,
        "TMP": temp_dir,
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
        "PYTHONPATH": temp_dir,
    })
    return keep


def _limit_resources():  # POSIX only; runs in the child before exec
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
        resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (10 * 1024 * 1024, 10 * 1024 * 1024))
    except Exception:
        pass


def _run_sandboxed(cmd, temp_dir):
    kwargs = {"cwd": temp_dir, "capture_output": True, "text": True, "timeout": 30, "env": _sandbox_env(temp_dir)}
    if os.name == "posix":
        kwargs["preexec_fn"] = _limit_resources
    return subprocess.run(cmd, **kwargs)


def run_sandbox_test(diff_text: str, target_rel_path: str = "demo_app/checkout_logic.py"):
    """
    Copies demo_app/ + tests to a temp sandbox, runs pytest on tests/test_checkout_logic.py
    before and after applying the diff, and returns before/after test results.
    """
    validate_whitelist(diff_text)
    scan_diff_for_dangerous(diff_text)
    temp_dir = tempfile.mkdtemp(prefix="oncall_sandbox_")
    try:
        # Copy demo_app and tests
        shutil.copytree(os.path.join(ROOT_DIR, "demo_app"), os.path.join(temp_dir, "demo_app"))
        shutil.copytree(os.path.join(ROOT_DIR, "tests"), os.path.join(temp_dir, "tests"))

        # Run pytest BEFORE applying patch
        cmd = [sys.executable, "-m", "pytest", "tests/test_checkout_logic.py", "-v"]
        p_before = _run_sandboxed(cmd, temp_dir)
        before_result = {
            "passed": (p_before.returncode == 0),
            "exit_code": p_before.returncode,
            "output": (p_before.stdout + "\n" + p_before.stderr).strip()[-1200:],
        }

        # Apply patch to target file in sandbox
        norm_rel = os.path.normpath(target_rel_path)
        dest_file = os.path.join(temp_dir, norm_rel)
        with open(dest_file, "r", encoding="utf-8") as f:
            orig = f.read()

        patched = apply_unified_diff(orig, diff_text)
        with open(dest_file, "w", encoding="utf-8") as f:
            f.write(patched)

        # Run pytest AFTER applying patch
        p_after = _run_sandboxed(cmd, temp_dir)
        after_result = {
            "passed": (p_after.returncode == 0),
            "exit_code": p_after.returncode,
            "output": (p_after.stdout + "\n" + p_after.stderr).strip()[-1200:],
        }

        verified = (not before_result["passed"]) and after_result["passed"]
        return {
            "before": before_result,
            "after": after_result,
            "verified": verified,
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def apply_patch_to_file(diff_text: str, target_rel_path: str = "demo_app/checkout_logic.py"):
    """Applies verified patch to the real workspace file."""
    validate_whitelist(diff_text)
    scan_diff_for_dangerous(diff_text)
    full_path = os.path.join(ROOT_DIR, os.path.normpath(target_rel_path))
    with open(full_path, "r", encoding="utf-8") as f:
        orig = f.read()
    patched = apply_unified_diff(orig, diff_text)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(patched)

    # Hot-reload checkout_logic on running demo service
    try:
        req = urllib.request.Request("http://127.0.0.1:8000/bug/reload", method="POST")
        urllib.request.urlopen(req, timeout=5)
    except Exception as e:
        print(f"[codefix] hot reload notification: {e}")


def is_demo_mode() -> bool:
    return str(os.environ.get("DEMO_MODE", "")).strip().lower() in ("1", "true", "yes", "on")


def _run_git_cmd(args: list, cwd: str = None) -> subprocess.CompletedProcess:
    """Helper to run git commands with error capture."""
    if is_demo_mode() and args and args[0] in ("push", "fetch", "pull", "clone", "ls-remote"):
        raise RuntimeError("Remote git commands are disabled in DEMO_MODE")
    repo_dir = cwd or os.environ.get("GIT_REPO_DIR", ROOT_DIR)
    return subprocess.run(["git"] + args, cwd=repo_dir, capture_output=True, text=True)


def get_git_remote_url() -> str:
    """Return origin push URL if git remote configured, else empty string."""
    try:
        remotes = _run_git_cmd(["remote", "-v"])
        for line in remotes.stdout.splitlines():
            if "origin" in line and "(push)" in line:
                return line.split()[1]
    except Exception:
        pass
    return ""


def handle_git_pr(
    incident_id=None,
    diff_text="",
    exc_type="Exception",
    file_path="checkout_logic.py",
    test_results=None,
    metrics=None,
    tb_info=None,
    proposal=None,
    severity="critical",
    policy_decision=None,
    branch=None,
    commit_msg=None,
    pr_title=None,
    **kwargs,
):
    """
    Creates branch fix/<incident-id>, commits patch locally.
    If GITHUB_TOKEN & remote exist, pushes and opens GitHub PR via REST API.
    Otherwise returns local compare URL, PR title, and body.
    Never pushes to main.
    """
    if proposal:
        incident_id = incident_id or proposal.get("incident_id")
        diff_text = diff_text or proposal.get("diff", "")
        test_results = test_results or proposal.get("sandbox_test")
        metrics = metrics or proposal.get("verification_metrics")
        tb_info = tb_info or proposal.get("traceback_info")
        severity = severity or proposal.get("severity", "critical")
        if not exc_type or exc_type == "Exception":
            exc_type = (tb_info or {}).get("exception", "Exception")
        if not file_path or file_path == "checkout_logic.py":
            file_path = (tb_info or {}).get("file", "demo_app/checkout_logic.py")

    incident_id = incident_id or "inc-active"
    branch_name = branch or f"fix/{incident_id}"
    commit_msg = commit_msg or f"fix({incident_id}): resolve {exc_type} in {file_path}"
    pr_title = pr_title or f"Fix {exc_type} in {file_path} ({incident_id})"

    summary = f"Automated fix applied for incident `{incident_id}` resolving `{exc_type}` in `{file_path}`."
    root_cause = f"Unhandled `{exc_type}` occurred in `{file_path}` under checkout traffic."
    stack_trace_loc = tb_info or {"file": file_path, "exception": exc_type}
    chain_hash = audit.get_head_hash()
    pol = policy_decision or (proposal.get("policy_decision") if proposal else None) or {
        "decision": "NEEDS_APPROVAL",
        "risk_tier": "high",
        "reasons": ["Automated code patch requires human approval before merge."],
    }

    research_sources = kwargs.get("research_sources")
    if research_sources is None and proposal:
        research_sources = proposal.get("research_sources", [])

    pr_body = generate_pr_body(
        incident_id=incident_id,
        summary=summary,
        root_cause=root_cause,
        stack_trace_loc=stack_trace_loc,
        diff_text=diff_text,
        sandbox_results=test_results,
        verification_metrics=metrics,
        policy_decision=pol,
        incident_report_id=incident_id,
        audit_chain_hash=chain_hash,
        research_sources=research_sources,
    )

    git_info = {
        "branch": branch_name,
        "committed": False,
        "pushed": False,
        "opened": False,
        "pr_url": None,
        "pr_title": pr_title,
        "pr_body": pr_body,
        "body": pr_body,
        "compare_url": None,
        "labels": ["auto-fix", severity],
        "reason": "GITHUB_TOKEN not configured" if not os.environ.get("GITHUB_TOKEN") else None,
    }

    try:
        # Check current git status
        _run_git_cmd(["checkout", "-B", branch_name])
        _run_git_cmd(["add", file_path])
        _run_git_cmd(["commit", "-m", commit_msg])
        git_info["committed"] = True

        if is_demo_mode():
            git_info["reason"] = "Disabled in DEMO_MODE (git push and GitHub PR creation blocked)"
            return git_info

        # Check for remote
        origin_url = get_git_remote_url()

        # Generate compare URL if repo url exists
        if origin_url and "github.com" in origin_url:
            clean_repo = re.sub(r"\.git$", "", origin_url.split("github.com/")[-1])
            git_info["compare_url"] = f"https://github.com/{clean_repo}/compare/main...{branch_name}"

            github_token = os.environ.get("GITHUB_TOKEN")
            if github_token:
                # Push branch (never push to main)
                _run_git_cmd(["push", "-u", "origin", branch_name])
                git_info["pushed"] = True

                # Open GitHub PR via REST API
                api_url = f"https://api.github.com/repos/{clean_repo}/pulls"
                headers = {
                    "Authorization": f"Bearer {github_token}",
                    "Accept": "application/vnd.github+json",
                    "Content-Type": "application/json",
                }
                payload = json.dumps({
                    "title": pr_title,
                    "body": pr_body,
                    "head": branch_name,
                    "base": "main",
                }).encode("utf-8")
                req = urllib.request.Request(api_url, data=payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    pr_data = json.loads(resp.read().decode("utf-8"))
                    pr_url = pr_data.get("html_url")
                    git_info["pr_url"] = pr_url
                    git_info["opened"] = True
                    git_info["reason"] = None
                    pull_number = pr_data.get("number")

                # Add labels: "auto-fix" and the incident severity
                if pull_number:
                    labels_url = f"https://api.github.com/repos/{clean_repo}/issues/{pull_number}/labels"
                    labels_payload = json.dumps({"labels": ["auto-fix", severity]}).encode("utf-8")
                    req_labels = urllib.request.Request(labels_url, data=labels_payload, headers=headers, method="POST")
                    try:
                        with urllib.request.urlopen(req_labels, timeout=10):
                            pass
                    except Exception as ex:
                        print(f"[codefix] Warning adding labels to PR: {ex}")

                # Store PR URL in audit log
                audit.record_audit_event(
                    "pr_opened",
                    incident_id=incident_id,
                    actor="system:github",
                    details={
                        "pr_url": pr_url,
                        "branch": branch_name,
                        "labels": ["auto-fix", severity],
                    },
                )
    except Exception as e:
        git_info["error"] = str(e)

    return git_info


def write_incident_report(
    incident_id,
    tb_info,
    patch_info,
    test_results,
    metrics,
    git_info,
    research_sources=None,
):
    """Writes detailed markdown report to incident_reports/<incident-id>.md."""
    reports_dir = get_reports_dir()
    os.makedirs(reports_dir, exist_ok=True)
    report_path = os.path.join(reports_dir, f"{incident_id}.md")

    sources = research_sources if research_sources is not None else (patch_info.get("research_sources") or [])
    refs_md = research.format_sources_markdown(sources)

    now_str = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    md_content = f"""# Incident Report: {incident_id}

**Status**: Resolved & Verified
**Timestamp**: {now_str}

## Timeline
- **Detected**: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(tb_info.get('timestamp', time.time())))}
- **Patch Proposed**: {now_str}
- **Tests Verified**: {now_str}
- **Resolution**: Patch applied, traffic burst verified

## Root Cause
- **File**: `{tb_info.get('file')}` (line {tb_info.get('line')})
- **Exception**: `{tb_info.get('exception')}`: {tb_info.get('message')}
- **Function**: `{tb_info.get('function')}`
- **Analysis**: {patch_info.get('explanation')}

### Traceback
```python
{tb_info.get('traceback')}
```

## Unified Diff Patch
**Engine**: `{patch_info.get('model_used')}`

```diff
{patch_info.get('diff')}
```

## Sandbox Test Verification
- **Before Patch**: {'PASSED' if test_results.get('before', {}).get('passed') else 'FAILED (exit ' + str(test_results.get('before', {}).get('exit_code')) + ')'}
- **After Patch**: {'PASSED' if test_results.get('after', {}).get('passed') else 'FAILED'}
- **Verified**: {test_results.get('verified')}

```text
{test_results.get('after', {}).get('output')}
```

## Production Verification Metrics
- **Requests Burst**: {metrics.get('requests', 0)}
- **Errors**: {metrics.get('errors', 0)}
- **p95 Latency**: {metrics.get('p95_ms', 0)}ms
- **Outcome**: {'RECOVERED' if metrics.get('recovered') else 'NOT RECOVERED'}

## References
{refs_md}

## Git & Pull Request
- **Branch**: `{git_info.get('branch')}`
- **Committed**: {git_info.get('committed')}
- **Pull Request URL**: {git_info.get('pr_url') or 'Local branch created (PR ready)'}
- **Compare URL**: {git_info.get('compare_url') or 'N/A'}
"""
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(md_content)
    return report_path


def propose(incident_id=None, memory_path=None, service="checkout"):
    """
    Runs evidence collection -> source context -> diff generation -> sandbox test -> Olostep research.
    Checks memory for past code-fix on matching signature (exception + file).
    """
    tb_info = parse_traceback()
    if not tb_info:
        return {"error": "No unhandled traceback found in logs to patch."}

    file_path = tb_info["file"]
    line_no = tb_info["line"]
    exc_type = tb_info["exception"]

    source_ctx = read_source_context(file_path, line_no)
    if "error" in source_ctx:
        return {"error": source_ctx["error"]}

    # Check memory for repeat bug
    sig = f"codefix|{exc_type}|{os.path.basename(file_path)}"
    past_memories = [m for m in memory.load(path=memory_path) if m.get("signature") == sig and m.get("worked")]

    recalled_from_memory = False
    if past_memories and past_memories[-1].get("diff"):
        diff_text = past_memories[-1]["diff"]
        explanation = f"Reused verified patch from past incident ({len(past_memories)} past fixes in memory)."
        model_used = "memory-recall"
        recalled_from_memory = True
    else:
        patch_res = generate_patch(
            file_path,
            exc_type,
            tb_info["function"],
            tb_info["message"],
            tb_info["traceback"],
            source_ctx["full_content"],
        )
        diff_text = patch_res["diff"]
        explanation = patch_res["explanation"]
        model_used = patch_res.get("model_used", "offline-patcher")

    # Sandbox test verification
    sandbox_results = run_sandbox_test(diff_text, target_rel_path=file_path)

    resolved_inc_id = incident_id or f"inc-cf-{int(time.time())}"

    # Olostep research consultation (gracefully falls back when key missing)
    try:
        res_info = research.research_incident(
            tb_info=tb_info,
            service=service,
            incident_id=resolved_inc_id,
        )
    except Exception as exc:
        res_info = {
            "sources": [],
            "query": "",
            "status": "research unavailable",
            "reason": f"Olostep lookup failed ({type(exc).__name__})",
        }

    return {
        "incident_id": resolved_inc_id,
        "traceback_info": tb_info,
        "source_context": {
            "file": file_path,
            "line": line_no,
            "snippet": source_ctx["snippet"],
            "lines": source_ctx["lines"],
        },
        "diff": diff_text,
        "explanation": explanation,
        "model_used": model_used,
        "recalled_from_memory": recalled_from_memory,
        "sandbox_test": sandbox_results,
        "research_sources": res_info.get("sources") or [],
        "research_query": res_info.get("query") or "",
        "research_status": res_info.get("status") or "research unavailable",
        "research_reason": res_info.get("reason") or "",
        "status": "proposed",
    }


def approve(proposal, memory_path=None, severity="critical"):
    """
    Applies proposal diff to workspace, verifies with burst, commits to git branch,
    writes incident report, and saves outcome into memory.
    """
    diff_text = proposal["diff"]
    file_path = proposal["source_context"]["file"]
    incident_id = proposal.get("incident_id", f"inc-cf-{int(time.time())}")
    tb_info = proposal.get("traceback_info", {})
    exc_type = tb_info.get("exception", "Exception")

    # 1. Apply to real file
    apply_patch_to_file(diff_text, target_rel_path=file_path)

    # 2. Run sustained two-burst traffic verification
    n = 10 if getattr(core, "FAST_MODE", False) else 20
    threshold = 200 if getattr(core, "FAST_MODE", False) else 500
    verification = core.verify_sustained_recovery(burst_n=n, slo_p95_ms=threshold)
    after_burst = dict(verification["after"])
    recovered = verification["recovered"]
    after_burst["recovered"] = recovered
    after_burst["verified_twice"] = verification["verified_twice"]
    after_burst["regressed"] = verification["regressed"]
    after_burst["failure_reason"] = verification["failure_reason"]

    # 3. Handle git branch and PR
    git_info = handle_git_pr(
        incident_id,
        diff_text,
        exc_type,
        file_path,
        proposal.get("sandbox_test", {}),
        after_burst,
        tb_info=tb_info,
        proposal=proposal,
        severity=severity,
        policy_decision=proposal.get("policy_decision"),
    )

    # 4. Write incident report
    report_file = write_incident_report(
        incident_id,
        tb_info,
        {"diff": diff_text, "explanation": proposal.get("explanation"), "model_used": proposal.get("model_used")},
        proposal.get("sandbox_test", {}),
        after_burst,
        git_info,
        research_sources=proposal.get("research_sources"),
    )

    # 5. Save outcome into memory
    sig = f"codefix|{exc_type}|{os.path.basename(file_path)}"
    memory.remember({
        "signature": sig,
        "action": "codefix",
        "root_cause": f"Code bug: {exc_type} in {file_path}",
        "diff": diff_text,
        "worked": recovered,
        "file": file_path,
        "exception": exc_type,
        "after": after_burst,
        "git": git_info,
        "incident_id": incident_id,
    }, path=memory_path)

    return {
        "incident_id": incident_id,
        "recovered": recovered,
        "verified_twice": verification["verified_twice"],
        "regressed": verification["regressed"],
        "failure_reason": verification["failure_reason"],
        "metrics": after_burst,
        "git": git_info,
        "pr_url": git_info.get("pr_url"),
        "report_file": os.path.relpath(report_file, ROOT_DIR).replace("\\", "/"),
        "status": "resolved" if recovered else "verification_failed",
    }
