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

## Host registration matrix

What each host on this machine now has, and how it got there. Anything not
listed here is unwired.

| host | stage skills | MCP server | verification hook | instructions |
|---|---|---|---|---|
| OpenCode | 27 stage skills, registered by adding the repo to the `skills` array as a source root | `opencode.jsonc` `mcp.servers.jobhunting` | not wired | paragraph in `~/.claude/CLAUDE.md`, which OpenCode also reads |
| Claude Code | one router skill at `~/.claude/skills/job-hunting/SKILL.md` | `settings.json` `mcpServers.jobhunting` | `settings.json` `PostToolUse` | paragraph in `~/.claude/CLAUDE.md` |
| Codex | the same router, reached through a junction at `~/.agents/skills/job-hunting` | `codex mcp add jobhunting` | `~/.codex/hooks.json` `PostToolUse` | paragraph in `~/.codex/AGENTS.md` |
| OpenClaw | junction at `~/.openclaw/skills/job-hunting`, exposing all 31 | `openclaw.json` `mcp.servers.jobhunting` | not wired | `TOOLS.md` and `HEARTBEAT.md` authored in the workspace |
| Hermes Bot (`jobhunt` profile) | the global skills path, 31 SKILL.md files visible | `profiles/jobhunt/config.yaml` `mcp_servers.jobhunting` | not wired | the profile's own `SOUL.md` |

Two notes on Phase 4 specifically, because both carry a responsibility the
earlier phases did not.

**The Hermes Bot profile is the only host that gets its own credentials.**
Per the Bot Mode docs, a Bot is a Hermes profile with isolated config,
memory, skills, credentials and chat history under
`~/.hermes/profiles/<name>/`. `hermes profile create jobhunt --clone-from
default` made one, and Hermes deliberately did not clone the Telegram
channel because two gateways would fight over one bot token. That profile
carries its own API keys, its own memory and its own cron, so it is the
one host where the pipeline cannot reach anything the rest of the machine
can. `hermes -p jobhunt doctor` validates the config, confirms it sees the
31 stage skills, and reports the added MCP stdio command as clean.

**Writing `HEARTBEAT.md` is writing an agent's operating manual.** The plan
flagged this: the heartbeat agent may be more capable than the pipeline,
so `HEARTBEAT.md` is deliberately narrow. It reconciles, lists what awaits
a human, and hands the request over. It explicitly does not claim, commit,
fill, or submit, and it says so in a list of things it does not authorize.
If the file ever appears to authorize one of those, `pipeline-rules.md`
Rule 1 wins. `TOOLS.md` carries the same boundary from the other side:
what the pipeline does, and the four things it refuses.

Two notes on how those were done, because both are choices a fork has to
make again.

**One router file, not three.** The router at
`~/.claude/skills/job-hunting/SKILL.md` is the single physical copy. Codex
reaches it through a junction at `~/.agents/skills/job-hunting`, which
Codex supports explicitly. OpenCode reads both directories as sources, so
it may see the skill twice and log a duplicate; that is the cost of one
file serving three hosts, and it is cheaper than three copies drifting.
The alternative was 27 directories per host, which is worse.

**Codex was registered with its own command, not a hand-edited file.**
`codex mcp add jobhunting -- python <path to server.py>` lets Codex write
its own TOML, which is right because the schema is Codex's to own. The
same reasoning applies to the hook and skills directories: junction and
append, never a rewrite. Every config touched was backed up first
(`config.toml.bak-before-jobhunting-2026-12-02`,
`hooks.json.bak-before-jobhunting-2026-12-02`,
`settings.json.bak-before-jobhunting-2026-12-02`).

## Verifying a registration

Do not trust the directory. Run the tool inside the host:

```
python mcp-server/server.py --selftest      # scrubber + tool surface
python mcp-server/test_tools.py             # 22 assertions, throwaway DB
python mcp-server/test_protocol.py          # 12 assertions, real stdio pipe
python mcp-server/test_transport.py         # 12 assertions, HTTP boundary
python mcp-server/test_second_candidate.py  # 22 assertions, full port
```

`test_protocol.py` is the one that matters for a host: it opens a real
stdio JSON-RPC pipe to a child process and completes `initialize`,
`tools/list` and `tools/call`. The others prove the tools behave, the
boundary holds, and the port works.

## What Phase 8 proves, and what it does not

`test_second_candidate.py` builds a whole independent install from
`git archive HEAD` in a temp directory, writes a synthetic candidate
record, and runs the pipeline against it end to end: install-check, the
migration chain, a verified artifact package, a generated resume, claim
and commit through the sweep, approval request and record, and
submit_check. It then greps every file in the second install for the
original candidate's identity. All 22 assertions pass, so the port works
for a stranger.

What it does not prove, stated rather than implied: that a closed bot can
reach it. That needs a tunnel and the bot's own account, and neither
exists yet. The transport test proves the write tools are absent on the
network instance; it does not prove a bot is connected.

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