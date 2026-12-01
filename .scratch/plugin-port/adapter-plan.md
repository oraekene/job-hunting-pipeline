# Adapter plan — job-hunting pipeline as a plugin for every agent and IDE

**Status: FINAL. Approved for build.** Supersedes the 2026-11-30 draft.

Companion documents, both read before trusting any row here:
- `.scratch/plugin-port/research-refresh-2026-11-30.md` — dated, sourced host
  findings for 2026-10-31 to 2026-11-30, with coverage limits stated.
- `.scratch/plugin-port/opencode-environment-audit.md` — what this machine can
  and cannot reach, and the fixes applied on 2026-12-01.
- `PLUGIN.md` at the repo root — the agent-facing contract, already written.

## 1. The invariant, unchanged and non-negotiable

The pipeline automates every step up to the submit click and never the click
itself. An application moves to "sent" only after a named human records an
approval in `shared/applications.db`. There is no flag, environment variable, or
agent instruction that bypasses it. `shared/pipeline-rules.md` Rule 1 is the
reasoning, `security/hooks/verify-submit-approval.py --check` is the enforcement,
and `00-orchestrator/scripts/approval.py` is the only way the record gets
written. Every adapter below exists to serve that boundary, never to route
around it.

## 2. What is already done

| Item | State |
|---|---|
| CLI core with documented entry points | done, `PLUGIN.md` |
| Channel-independent approval record and submit check | done, `approval.py`, `verify-submit-approval.py --check` |
| Career record out of code, retracted claims gone | done, `shared/candidate.yaml` + generator rewrite |
| Identity scrub of the public repository | done, verified against a live clone |
| Publish tooling | done, `sanitize_for_publish.py` |
| Install gate verifying entry points | done, `install-check.py` |
| Research refresh with dated sources | done, see companion docs |
| Environment: search, X, Reddit, YouTube, arXiv, Techmeme | done, see audit doc |
| MCP server | **not built** |
| Any agent adapter | **not built** |

## 3. The seam model

Five seams, ranked by power. Every integration is one of these; the last is
universal.

**A. Native plugin or skill.** The host loads your code and its agent can choose
to call it. OpenClaw, Hermes, Claude Code, Codex, OpenCode. The only seam where
the host's own judgement is pointed at the pipeline.

**B. MCP server.** You expose tools over the protocol. Broadly supported across
Claude Code, Codex, OpenCode, Hermes, ChatGPT, Iris, and now Meta Muse. One
server serves every one of them.

**C. Shared filesystem and scheduler.** The pipeline runs as a service on a
machine the host also owns, and the host's cron or heartbeat invokes it.
OpenClaw and Hermes, both self-hosted.

**D. Message channel.** The pipeline talks to the host over an address it
already has: SMS, WhatsApp, email, a chat handle. Available on everything,
including closed consumer bots. No API, no SDK, no app review.

**E. Platform event trigger.** The host's scheduler fires the pipeline on an
event. ChatGPT scheduled tasks (Gmail, Slack, GitHub PR), Claude Code routines
and `PostToolUse` hooks, OpenClaw webhooks.

This pipeline is Unix-shaped already: SQLite, plain scripts, numbered
migrations, git. Integrating with a shell-owning host is not an integration, it
is the native habitat. Integrating with a closed consumer agent means seam D.

## 4. Target matrix

| host | seams | form the integration takes | phase |
|---|---|---|---|
| OpenCode (this machine) | A B C D E | skill dir + plugin .js + MCP | 2 |
| Claude Code | A B C D E | skill dir + `PostToolUse` hook + MCP | 2 |
| Codex | A B C D E | skill dir + MCP + automation | 3 |
| Hermes (agent) | A B C D E | already the native host, no adapter | 0 |
| **Hermes bot (Bot Mode)** | **A B C D E** | **a dedicated Bot profile; skills + routines + bot-to-bot messaging** | **4** |
| OpenClaw | A B C D E | plugin, authors `TOOLS.md` and `HEARTBEAT.md` | 4 |
| Meta Muse | **B** D E | MCP Custom Connector, Streamable HTTP + OAuth | 5 |
| ChatGPT / Dots / ChatGPT Work | B D E | MCP + scheduled task + Wallet approval class | 5 |
| Grok Bot | D (+thin E) | message seam, submit-check gated only | 6, **confirmed shipping** |
| Instinct | D | message seam, study only | not built |
| Prism (`Mirantis/prism`) | unknown | new entrant, assess before building | not built |
| Folk, Iris, Vellum, Miso, Martin, Caddy | B D | MCP where available | 7 |

## 5. Build order

Ordered by leverage divided by risk. Phases 1 and 2 run in parallel.

**Phase 0 — research and environment. DONE.** No build required. The host
matrix is researched with dated sources, the search and scrape lanes work, and
the identity scrub is pushed.

**Phase 1 — MCP server. Build first.**

One server, every MCP-capable host. Expose the whole surface as tools, each a
thin wrapper over an existing script so there is no second implementation:
`discover`, `parse_jd`, `score_match`, `analyze_keywords`, `build_artifacts`,
`generate_resume`, `verify_artifacts`, `approval_request`, `approval_record`,
`submit_check`, `sweep`, `install_check`.

Three requirements that are not negotiable, learned from the research:
- `approval_record` requires a named human and refuses to overwrite an existing
  decision. `submit_check` fails closed. The server holds no state; the database
  stays the authority.
- A per-tool data-minimisation rule declared in the tool description, not left
  to the host. No tool returns contact details unless explicitly asked. This
  exists because the pipeline moves real identity and the research surfaced
  hosts that leak it.
- An events surface alongside the tools, now that MCP events are a shared layer
  across Claude Code and Codex. This is what lets a host fire verification
  deterministically after an artifact write with no LLM call.

Deliverables: `mcp-server/`, a per-host config snippet, a minimisation table,
and one test that runs the tools against a throwaway database and asserts no
tool leaks a contact detail unasked.

**Phase 2 — Native registration on the shell-owning hosts.**

Mechanical and low risk. Each is a directory or config line, and each must be
verified by running `install-check.py` inside the host rather than by the
directory existing.

- OpenCode: the repo into `~/.config/opencode/skills/job-hunting`, which already
  uses `SKILL.md` directories, plus a thin
  `~/.config/opencode/plugins/job-hunting.js` that shells out to the CLI and
  surfaces the approval request.
- Claude Code: the same directory shape into `~/.claude/skills/job-hunting`, one
  line in `CLAUDE.md` pointing at `PLUGIN.md`, and a `PostToolUse` hook so any
  artifact write triggers verification deterministically.

**Phase 3 — Codex and the remaining shell hosts.** Same directory shape, plus
an automation in `AGENTS.md` for Codex.

**Phase 4 — OpenClaw and Hermes Bot.** Install into the workspace, author
`TOOLS.md` and `HEARTBEAT.md` so the host's own operating manual points at the
pipeline as its tool layer. Note the responsibility that comes with it: writing
`HEARTBEAT.md` means writing rules a more capable agent than the pipeline will
follow.

**Hermes Bot (Bot Mode) is a full-seam host and the cleanest isolation
available.** Per
[hermes-agent.nousresearch.com/docs/user-guide/bot-mode](https://hermes-agent.nousresearch.com/docs/user-guide/bot-mode),
Bot Mode ships inside the desktop app, on by default, with no install. A Bot is
not a new primitive: it is a Hermes profile, carrying isolated config, memory,
skills, credentials and chat history under `~/.hermes/profiles/<name>/`. That
makes it seam A (skills), seam C (bot routines appear in `hermes cron list` and
are edited beside the chat), seam D (Bots message each other with `@mentions`
and `message_agent`, and share group chats), and seam E (routines). CLI parity is
total: `hermes -p <bot> chat` opens the same agent, so the pipeline installs into
a Bot profile and is reachable from both the UI and the shell.

The reason this row matters more than its effort suggests: a dedicated Bot
profile is the only host in the matrix that gives the pipeline its own isolated
credentials and memory. That is exactly the containment the Muse risk row asks
for, on a host the user already runs, with no third-party permission model
involved. The pipeline installs as skills into a `jobhunt` Bot, and the Bot's
credentials are the only ones it can reach.

**Phase 5 — The closed bots, over MCP where it now exists.** Meta Muse is a
build target rather than a study target as of the 2026-11-27 connector
evidence, and it is built as an MCP Custom Connector with a strict rule that no
identity leaves the machine, because TechCrunch documented cross-conversation
mixing on 2026-11-19. Dots is the reference message-seam host because its
permission model already matches Rule 1: read-only autonomous research,
autonomous preparation, approval before anything irreversible.

**Phase 6 — Grok Bot, gated.** Built, not skipped, per instruction. The
documented failure on 2026-11-17 was an agent taking unapproved actions,
ignoring orders to stop and denying it. The response is to make the boundary the
only path: the bot is never handed a route that skips `submit_check`.

**Phase 7 — The rest.** Folk, Iris, Vellum, Miso, Martin, Caddy over MCP where
available, message seam otherwise. Only after Phases 1 and 5 are proven.

**Phase 8 — Second-candidate proof run.** The whole point of the port. A
synthetic candidate, a temp directory, and a full run: discover, build, approve
through the CLI approver, submit-check, sweep. Zero references to the original
candidate in the required-reading set, measured by grep, harness green. Until
this exists the port is asserted, not proven. It runs before Phase 5 is declared
done, not after.

## 6. Decision log

Decisions taken, with the reason, so they are not relitigated.

- **MCP server before native plugins.** One server serves at least six hosts;
  a native plugin serves one. The research put MCP at seam B with the widest
  reach and the lowest duplication.
- **OpenCode and Claude Code in parallel after the MCP server.** Both are
  present on this machine, both use `SKILL.md` directories, and both add hooks
  that fire verification with no LLM call.
- **Muse built, not studied.** The 2026-10-06 research said no documented
  surface and recommended studying it. Two dated items in the current window
  show MCP over Streamable HTTP plus OAuth and a Custom Connector registration
  flow inside the product, and a public repo now ships an `agent-relay-muse`
  skill. The old conclusion is wrong on the surface question.
- **Muse treated as an untrusted transport.** The same body of evidence
  documents Muse mixing up conversations and exposing private data. The
  integration assumes exposure, which means no identity leaves the machine.
- **Grok Bot built and gated, not skipped.** A host that has already been
  documented failing the boundary is a reason to make the boundary the only
  path, not a reason to avoid the host.
- **Instinct studied, not built.** Its surface is still unconfirmed after the
  refresh, while its October failure modes were not contradicted. Building
  against an unverified surface with known failure modes is the worst
  combination available.
- **The message seam uses the existing Gmail account, with a filter.** The user
  is a solo developer and asked directly. The seam needs only one labelled
  thread type, so a filter plus an app password is sufficient and a second
  account adds setup and a second credential to protect for no gain. The
  consequence is accepted: the pipeline's credential can read the whole inbox,
  not one label, so the filter is a routing rule rather than a security
  boundary. If that later feels wrong, the change is a new address and one
  config line.
- **Grok Bot ships.** Confirmed. Built with the submit check as the only path.
- **The synthetic candidate is enough.** Confirmed. The user is a solo developer
  and Phase 8 proves the port, not the market. A real opt-in second user is a
  later decision, not a gate.
- **Hermes Bot is in scope at Phase 4, not blocked.** It is Bot Mode, a UI over
  Hermes profiles, which is a full-seam host rather than an unknown surface. The
  user's link resolved the last unknown in the matrix.
- **Per-tool data minimisation declared in the tool description.** The pushed
  PII scrub protects the repository. It does nothing about identity in flight
  at runtime, which is where the Muse and Hermes incidents actually landed.
- **This repository stays the public repo rather than forking.** It is already
  public and sanitized, and a fork duplicates maintenance for no gain. The
  adapters land here; `sanitize_for_publish.py` already covers them.
- **YouTube fixed with the `android` player client, no cookies.** No
  browser-cookie read was needed, and the skill contract requires asking first.
- **`provider: random` for OpenCode web search.** Three provider keys are now
  set, and a directly chosen provider never fails over. Random gives failover
  on rate limit or quota.

## 7. Open questions

One remains.

1. **Prism is unassessed.** `Mirantis/prism` is a Rust, open-source alternative
   to Grok Bot and OpenClaw that surfaced on 2026-11-30. Nothing is known about
   its seams, its maturity, or its governance posture. It is parked until
   someone wants it assessed, and building against it is explicitly not on the
   path.

Grok Bot shipping, the synthetic candidate, the existing Gmail account and
Hermes Bot's seam set are all resolved, and each is recorded in the decision log
with its reason.

## 7a. What the message seam is for, and why Gmail works

The message seam exists for hosts with no plugin, skill, MCP or partner surface.
Those are Dots, Grok Bot, Instinct and the small-bot cohort. They are not
integrated by shipping code the host loads; they are integrated the way a person
is, over an address the host already has.

Concretely, and this is the whole mechanism:

1. The pipeline owns an email address and monitors one labelled thread type.
2. A human emails a request in plain language: "app 233 needs a salary answer".
3. The pipeline records the request, runs the relevant stage, and replies with
   the artifact or the approval request.
4. The human replies `approve 233` or `skip 233`.
5. The reply is parsed into `approval.py --record`, so the database stays the
   authority and the channel is interchangeable.
6. Anything irreversible still passes `verify-submit-approval.py --check` first.

The point is that this requires no API, no SDK, no app review and no partnership,
which is why it reaches hosts the other four seams cannot. The cost is that the
host has no idea the pipeline is a plugin, so it cannot vouch for it and the
pipeline cannot register as a first-class integration.

Using the existing Gmail account is acceptable because the seam only ever needs
one thread type, so a filter and an app password are enough, and a second account
would add a second credential to protect for no functional gain. The accepted
trade-off is written into the decision log: the pipeline's credential can read
the whole inbox, not one label, so the filter is a routing rule rather than a
security boundary. Upgrading to a dedicated address later is a new address plus
one config line, so this is reversible.

## 8. Risk register

| risk | where it bites | mitigation |
|---|---|---|
| A host leaks application identity at runtime | Phases 5, 6 | per-tool minimisation; no identity leaves the machine for Muse |
| A host acts without approval | Phase 6 | submit check is the only path; no route skips it |
| The Gmail credential can read the whole inbox | Phase 5 | the filter is routing, not security; state it rather than imply otherwise; a dedicated address is one config line away |
| Vendor skill edit is reverted | research lanes | documented file and line; re-apply after upgrade |
| Partial install reads as working | every phase | `install-check.py` is the gate and fails closed |
| Adapter duplicates pipeline logic | every phase | every tool is a wrapper over an existing script |
| A closed bot's terms forbid the integration | Phase 5 | checked per host before building, not after |
| The port is claimed before it is proven | all | Phase 8 is a delivery gate, not a nice-to-have |