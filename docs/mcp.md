# OnCall AI MCP Server

The OnCall AI MCP server exposes read-only incident telemetry, memory/Olostep research, audit verification, and a **propose-only** remediation queue over the Model Context Protocol (`stdio` transport) using the official `mcp` Python SDK.

## Safety & Approval Queue Rule

An MCP client (such as Claude Desktop or Antigravity) can inspect incidents and **propose** a fix, **never apply or approve one**.

- `propose_fix` writes the proposal to `data/approval_queue.json` with `status: "pending_approval"` and logs `actor: "mcp:propose_fix"`.
- Even if a policy action is low-risk, MCP proposals are forced to `NEEDS_APPROVAL`.
- There is **no** MCP tool to apply or approve a fix. Human approval must happen in the **Dashboard** or **Telegram** bot, enforced by the policy engine (`agent/policy.py`).
- Every MCP tool call is recorded in `audit/audit.log` with `actor: "mcp:<tool>"`.

## Exposed MCP Tools

| Tool | Purpose |
|---|---|
| `list_incidents` | List incidents (optional `status`, `service` filters) |
| `get_incident` | Retrieve full details for an `incident_id` |
| `get_evidence` | Fetch incident evidence or collect live log/metric evidence |
| `search_known_issues` | Search local agent memory + Olostep web research |
| `propose_fix` | Enqueue a fix proposal in the human approval queue (never applies) |
| `list_pending_approvals` | List proposals awaiting human approval |
| `get_audit_log` | Read hash-chained audit entries |
| `verify_audit_chain` | Verify SHA-256 cryptographic integrity of the audit log |

## Running Standalone

From the repository root:

```bash
python -m agent.mcp_server
```

On Windows with the project virtual environment:

```powershell
.venv\Scripts\python -m agent.mcp_server
```

## Connecting from Claude Desktop (`claude_desktop_config.json`)

Add the following entry to your `claude_desktop_config.json` (on Windows: `%APPDATA%\Claude\claude_desktop_config.json`, on macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "oncall-agent": {
      "command": "C:\\Users\\shaa0\\oncall-agent\\.venv\\Scripts\\python.exe",
      "args": ["-m", "agent.mcp_server"],
      "cwd": "C:\\Users\\shaa0\\oncall-agent",
      "env": {
        "DATA_DIR": "C:\\Users\\shaa0\\oncall-agent\\data",
        "OLOSTEP_API_KEY": ""
      }
    }
  }
}
```

On macOS/Linux, adjust `"command"`, `"cwd"`, and `"DATA_DIR"` to your virtual environment and repository path (e.g. `"/path/to/oncall-agent/.venv/bin/python"`).
