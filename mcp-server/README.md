# job-hunting MCP server

One server serves every MCP-capable host: OpenCode, Claude Code, Codex,
Hermes, ChatGPT, Iris, Meta Muse. Every tool is a thin wrapper over an
existing script in this package, so there is no second implementation of
any pipeline logic and no state held here. `shared/applications.db` stays
the only authority.

## Install and verify

```
python mcp-server/server.py --selftest      # scrubber + tool surface, no host
python mcp-server/test_tools.py             # 22 assertions against a throwaway DB
```

`test_tools.py` builds a scratch database from the real migration chain,
seeds it with a contact detail, and asserts both non-negotiables: that no
tool returns a contact detail unasked, and that the submit boundary fails
closed on every path. It never touches `shared/applications.db`.

## Per-host configuration

OpenCode, `~/.config/opencode/opencode.jsonc`:

```jsonc
{
  "mcp": {
    "servers": {
      "jobhunting": {
        "type": "local",
        "command": ["python", "C:\\Users\\rotim\\AppData\\Local\\hermes\\skills\\job-hunting\\mcp-server\\server.py"]
      }
    }
  }
}
```

Claude Code, `.mcp.json` at the project root or `~/.claude.json`:

```json
{
  "mcpServers": {
    "jobhunting": {
      "command": "python",
      "args": ["C:\\Users\\rotim\\AppData\\Local\\hermes\\skills\\job-hunting\\mcp-server\\server.py"]
    }
  }
}
```

Any other MCP host: run `python mcp-server/server.py` over stdio and speak
JSON-RPC 2.0. That is the whole contract.

## Tool surface

Eleven tools. None of them submits an application, and no tool can be
composed into one.

| tool | wraps | returns |
|---|---|---|
| `install_check` | `00-orchestrator/scripts/install-check.py --json` | install report, CRITICAL means stop |
| `approval_list` | `approval.py --list` | applications awaiting a human decision |
| `approval_request` | `approval.py --request <id>` | the request text a human reads |
| `approval_record` | `approval.py --record <id>` | RECORDED, REFUSED or BLOCKED |
| `submit_check` | `verify-submit-approval.py --check <id>` | ALLOWED or BLOCKED |
| `generate_resume` | `generate_resume.py --app-id <id>` | the saved docx path |
| `verify_artifacts` | `verify_app_artifacts.py <pkg>` | PASS/FAIL per check |
| `sweep_reconcile` | `pipeline_processor.py --reconcile` | outbox and stale-row resolution |
| `sweep_claim` | `pipeline_processor.py --claim <id>` | claim result |
| `sweep_commit` | `pipeline_processor.py --app-id <id>` | staged, or the reason it refused |
| `approval_queue` | `pipeline_processor.py --approval-queue` | staged rows never yet pinged |

Not exposed, deliberately: discovery. `shared/run_discovery.py` is a
minutes-long network scan with no flags, which is a cron job, not an
interactive tool. Invoke it from the sweep, not from a chat.

## Data minimisation

The rule is per tool, not global: **no tool returns a name, email, phone,
address or city.** The clause is written into every tool description so a
host reads it before it asks, and a pattern-based scrubber runs over every
tool's return value as a second layer.

The scrubber matches the *shape* of a contact detail rather than this
candidate's values. That is deliberate: it needs no access to
`shared/candidate.yaml`, so it works unchanged for any candidate and does
not itself become a place where identity is stored. Documentation
placeholders (`you@gmail.com`, `jane@company.com`, `example.com`, `+000`)
pass through, so example text in a tool's output is not mangled.

| tool | can return identity? | why |
|---|---|---|
| `install_check` | no | reports files and versions |
| `approval_list`, `approval_queue` | no | company, role, status, score |
| `approval_request` | no | company, role, score, gaps, paths |
| `approval_record` | no | records a decision; the human's own name, not the candidate's |
| `submit_check` | no | ALLOWED or BLOCKED with an id |
| `generate_resume` | no | a file path on disk |
| `verify_artifacts` | no | PASS/FAIL lines |
| `sweep_reconcile`, `sweep_claim`, `sweep_commit` | no | row ids and stage names |

One thing this does not cover, stated rather than implied: the scrubber
protects tool *output*. It does not protect a host that reads
`shared/candidate.yaml` directly, because that file is the candidate's own
data and a host with a shell can open it. The boundary for that is the
per-host isolation decision, not this server.

## The approve loop, through these tools

1. `install_check` — confirm the package is whole.
2. `sweep_reconcile` — ingest, resolve stale rows.
3. `sweep_claim` then `sweep_commit` — stage one application.
4. `approval_list` — see what is waiting.
5. `approval_request` — get the text, carry it to a human over any channel.
6. `approval_record` with a named human — the decision lands in the database.
7. `submit_check` — the only test of whether submitting is permitted.
8. The host presses the submit control itself, or does not.