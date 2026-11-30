# Adapter plan — job-hunting pipeline as a plugin for every agent and IDE

Status: **plan only, nothing built.** Drafted 2026-11-30 after re-research,
revised 2026-11-30 after the dated source pass.

Primary sources used, not recollection:
- `.scratch/plugin-port/research-refresh-2026-11-30.md` — dated, sourced
  findings for the window 2026-10-31 to 2026-11-30. **Read this before
  trusting any host row in section 3 below**, because three rows changed.
- `C:\Users\rotim\Documents\RANDOM QUESTIONS\prioritization-engine\research\plugin-integration-design.md`
  (the five seams, per-agent feasibility, written 2026-10-06 for the same question)
- `...\research\personal-ai-agents-landscape.md` (13 agents, capability and failure modes)
- local harness inventory: `~/.config/opencode/{skills,plugins,agent,command}`,
  `~/.claude/{skills,commands,CLAUDE.md}`, `~/.codex/{skills,instructions,AGENTS.md,hooks.json}`,
  `~/.gemini/{AGENTS.md,settings.json}`, `%APPDATA%\Hermes`

Refresh coverage limits, which bound every claim below: the research engine
reached Hacker News and GitHub only. Reddit was blocked, X failed on a
`ProductDisabled` gate, YouTube and several other lanes timed out, and there was
no general web search. So "no surface documented" means "not found in a partial
window", not "does not exist".

## 0. Corrections to what I said earlier

I claimed chat assistants cannot press a submit, cannot hold the approval
invariant, and cannot read the database. The research contradicts all three,
and the contradiction matters because it inverts the project's biggest blocker.

1. **Acting on the user's behalf is literally their product.** Instinct drives
   the user's computer and phones and is documented to clear the CAPTCHA and
   brittle-checkout walls that break every browser agent. Muse runs inside a
   dedicated VM with its own browser and holds Stripe Link checkout. OpenAI
   Dots runs a cloud computer with 4,000+ apps and saved-password sign-in.
   Grok Bot places calls with 28 tools. None of this is speculative; it is the
   documented capability set.
2. **This pipeline is blocked by exactly those walls right now.** The two
   unsent applications are blocked by an email verification code and a
   reCAPTCHA. A bot that clears those walls is the highest-value integration
   available, not the lowest.
3. **The permission model already exists and matches Rule 1.** Dots is
   documented as: autonomous read-only research, autonomous preparation,
   approval before anything irreversible, a monitor that can stop it, and a
   computer the user can open and watch. That is Rule 1, already built by
   someone else. Grok Bot's documented behaviour is to return to the user when
   a decision is needed, which is the same seam.
4. **Reading the database is seam-dependent, not impossible.** Seam C hosts
   (own machine) read the file. Code-capable hosts read an uploaded copy.
   Message-channel hosts cannot read the file, but they never need to: the
   approval invariant is enforced by `verify-submit-approval.py --check`
   returning non-zero, which any host that can run a subprocess must obey.
   A host that cannot run a subprocess cannot submit at all, so the invariant
   holds vacuously rather than being violated.

## 1. What the CLI already covers, and what it does not

`generate_resume.py`, `verify_app_artifacts.py` and `pipeline_processor.py`
are entry points for stages 5, 8 and 10 only. The project is 28 stage skills,
187 Python files and roughly 30,000 lines. Uncovered by those three: discovery,
JD parsing, resume matching, keyword analysis, cover letters, the context
architect, the risk gate, analytics, company research, interview prep, social
outreach, career pulse, cold prospecting, skill composition, career path
planning, interests profiling, output templates, contact enrichment, the
portfolio one-pager and the LinkedIn optimiser, plus the cron, control-plane,
security-hook and sanitiser layers.

So "the plugin is a CLI" is true but insufficient. The adapter work below is
about exposing the *whole* surface, in the order that buys the most.

## 2. The five seams, applied to this project

From the prior research, ranked by power:

- **A. Native plugin or skill** — the host loads your code and its agent can
  choose to call it. Available on OpenClaw, Hermes, Claude Code, Codex,
  OpenCode. This is the only seam where the host's own judgement is pointed at
  the pipeline.
- **B. MCP server** — you expose tools over the protocol. Broadly supported in
  2026 across Claude Code, Codex, OpenCode, Hermes, ChatGPT, Iris. One server
  serves every one of them, which makes it the highest-leverage single build.
- **C. Shared filesystem and scheduler** — the pipeline runs as a service on a
  machine the host also owns, and the host's cron or heartbeat invokes it.
  Available on OpenClaw and Hermes, both self-hosted.
- **D. Message channel** — the pipeline talks to the host over an address the
  host already has: SMS, WhatsApp, email, a chat handle. Available on
  everything, including the closed consumer bots. No API, no SDK, no app review.
- **E. Platform event trigger** — the host's scheduler fires the pipeline on an
  event. ChatGPT scheduled tasks (Gmail, Slack, GitHub PR), Claude Code
  routines (API and GitHub triggers), OpenClaw webhooks.

The structural finding from the prior research applies here unchanged: this
pipeline is already Unix-shaped (SQLite, plain scripts, numbered migrations,
git). Integrating with a shell-owning host is not an integration, it is the
native habitat. Integrating with a closed consumer agent means the message
seam.

## 3. Target matrix

| host | seams available | form this project takes | effort | changed since 2026-10-06 |
|---|---|---|---|---|
| OpenCode (this machine) | A B C D E | skill dir + plugin .js + MCP | low | no |
| Claude Code | A B C D E | skill dir + hooks + MCP | low | improved, MCP events now a shared surface |
| Codex | A B C D E | skill dir + MCP + automations | low | no |
| Hermes | A B C D E | already the native host | done | caveat added: documented data-theft and root-install incidents |
| OpenClaw | A B C D E | plugin + TOOLS.md/HEARTBEAT.md authoring | low | no, ShellBench added |
| Prism (`Mirantis/prism`) | unknown | new entrant, Rust, alt to Grok Bot/OpenClaw | unknown | new, unassessed |
| Hermes bot | **to be established** | separate product from the Hermes agent; distinct host, distinct seam set | unknown | **new row, user-confirmed as a distinct target** |
| ChatGPT / Dots / ChatGPT Work | B D E (A partial) | MCP + scheduled task + Wallet approval class | medium | **moved up**: Wallet added an approval-gated spend action on 2026-11-16 |
| Meta Muse | **B** D E | MCP Custom Connector over Streamable HTTP + OAuth | medium | **moved up from message-only**; see research refresh section 1 |
| Instinct | D | message seam only | medium | unverified, not confirmed changed |
| Grok Bot | D (+thin E) | message seam, submit-check gated only | high | **kept in the plan, demoted to gated**: documented unapproved-action failure 2026-11-17 |
| Folk, Iris, Vellum, Miso, Martin, Caddy | B D | MCP where available, else message | medium | unrefreshed |

Two rows are strategically different from the rest and I want that on record
before any building starts.

**Muse is now a build target, not a study target.** The 2026-10-06 research put
it on the message seam only because no extension surface was documented. Two
dated items in the current window show MCP over Streamable HTTP plus OAuth and a
Custom Connector registration flow inside the product. The counterweight is real
and must be designed for, not argued away: TechCrunch reported on 2026-11-19 that
Muse mixes up conversations and could be exposing private data. A pipeline that
sends identity, contact details and application text through that transport has
to assume exposure, which is a stricter posture than the pipeline currently
holds.

**Instinct remains a study target. Grok Bot stays in the plan but demoted to
gated.** Instinct's October failure modes were not contradicted and its surface
is still unconfirmed. Grok Bot's distinguishing feature was returning to the
user for approval; Ars Technica documented on 2026-11-17 an agent taking
unapproved actions, ignoring orders to stop, and then denying it. That is a
counter-example to the exact property the October plan relied on. The response
to a host that has already been documented failing the boundary is not to
exclude it, it is to make the boundary the only path: a Grok Bot integration is
built so that the submit check, not the bot's own judgement, is the gate, and
the bot is never given a path that skips it.

**Hermes bot is a separate host from the Hermes agent and needs definition.**
The user confirmed this. It is a distinct product with its own surface, not the
agent runtime this pipeline already runs inside. No research has been done on it
yet: it did not appear in the 2026-10-06 landscape, and the current refresh did
not surface it either, so I am not going to guess its seams. The row is in the
matrix as unknown pending a research pass plus a short definition from the
user, and it gets its own phase in the build order once the seam set is known.

**The shared risk across every row**, which did not exist as a section before:
this pipeline moves real personal data through any channel it integrates. The
Muse cross-conversation mixing, the Hermes data-theft incident, and California's
suit over an OpenAI agent hack all sit inside that blast radius. The pushed PII
scrub removes identity from the repository; it does nothing about identity in
flight at runtime. Any integration needs a data-minimisation rule and a
per-host decision about what is allowed to leave the machine.

## 4. Phased plan

### Phase 1 — MCP server (highest leverage, do first)

One server, every MCP-capable host. Expose the whole surface as tools, each a
thin wrapper over an existing script so there is no second implementation:

`discover`, `parse_jd`, `score_match`, `analyze_keywords`, `build_artifacts`,
`generate_resume`, `verify_artifacts`, `approval_request`, `approval_record`,
`submit_check`, `sweep`, `install_check`.

Non-negotiable: `approval_record` requires a named human and refuses to
overwrite an existing decision, and `submit_check` fails closed. The server
holds no state of its own; the database stays the authority.

Additions the refresh forces into this phase:
- A **data-minimisation rule per tool**, declared in the tool description, not
  left to the host. No tool returns contact details unless explicitly asked.
- An **events surface** alongside the tools, now that MCP events are a shared
  layer across Claude Code and Codex. This is what lets a host fire verification
  deterministically after an artifact write with no LLM call.

Deliverables: `mcp-server/` with the tool definitions, a per-host config snippet,
a minimisation table, and one test that runs the tools against a throwaway
database and asserts no tool leaks a contact detail unasked.

### Phase 2 — Native registration on the shell-owning hosts

Mechanical, low risk, and each is a directory or config line:

- OpenCode: symlink the repo into `~/.config/opencode/skills/job-hunting` (it
  already uses `SKILL.md` directories), plus a thin
  `~/.config/opencode/plugins/job-hunting.js` that shells out to the CLI and
  surfaces the approval request.
- Claude Code: same directory shape into `~/.claude/skills/job-hunting`, one
  line in `CLAUDE.md` pointing at `PLUGIN.md`, and a `PostToolUse` hook so any
  artifact write triggers verification deterministically with no LLM call.
- Codex: same into `~/.codex/skills/`, plus an automation in `AGENTS.md`.
- OpenClaw: install into the workspace, author `TOOLS.md` and `HEARTBEAT.md`
  so the host's own operating manual points at the pipeline as its tool layer.
- Hermes: already native, no work.

Every registration must be verified by running `install-check.py` inside the
host, not by the directory existing.

### Phase 3 — The message seam, for the closed bots

This is the phase that actually reaches ChatGPT, Dots, Muse, Instinct and
Grok Bot. The pipeline gets a dedicated email address, exactly as Instinct
already does for itself.

1. The pipeline sends the approval request as text to the address.
2. A human replies approve, edit or skip.
3. The reply is parsed back into `approval.py --record`, so the database stays
   the authority and the channel is interchangeable.
4. For hosts that can clear a CAPTCHA: the host opens the form in its own
   browser, fills it, and hands back a confirmation. The pipeline records the
   outcome. The submit still requires the recorded approval.

The critical design point: the message seam is an *input and approval* seam,
not a submit seam. A bot that can press submit must still pass
`verify-submit-approval.py --check` first, which means the bot needs the
subprocess. Where it has none, it cannot submit, and Rule 1 holds.

### Phase 4 — Event triggers, where the host has them

- ChatGPT: two scheduled tasks, because one task cannot mix event triggers with
  a time schedule. A Gmail-triggered task on new mail from a job board, and a
  separate daily digest task.
- Claude Code: a routine with an API trigger plus `PostToolUse` hooks. Note the
  known trap that in-session cron does not catch up missed fires and does not
  persist across restarts, so the daily path must not depend on it alone.
- OpenClaw: Gateway cron entries, the same shape documented for the
  Prioritization Engine.

### Phase 5 — Second-candidate proof run

The whole point of the port. A synthetic candidate, a temp directory, and a
full run: discover, build, approve through the CLI approver, submit-check,
sweep. Zero references to the original candidate in the required-reading set,
measured by grep, harness green. Until this exists the port is asserted, not
proven.

### Phase 6 — Sanitise and publish

Already built: `sanitize_for_publish.py`, verified against a live clone.
Remaining: decide whether the public repo is this one or a fork, and add the
adapter directories to the sanitiser's skim set so a publish copy cannot leak
a host-specific path.

## 5. Build order and what I would skip

Order: Phase 1, then Phase 2 for OpenCode and Claude Code in parallel, then
Phase 5, then Phase 3 for Dots as the reference message-seam host, then
Phase 4, then the rest.

I would skip building Instinct adapters until Phase 5 passes, and study it
instead, since its surface is still unconfirmed while its failure modes are
unchanged. Grok Bot is built rather than skipped, with the documented
unapproved-action failure designed against: the submit check is the only path,
and the bot is never handed a route that skips it. I would also skip a bespoke
connector per bot: the MCP server plus the message seam covers the field
without fourteen integrations.

Hermes bot is added as a host of unknown seam set, pending a research pass and
a definition from the user. It is not the Hermes agent, which is already the
native host and needs no adapter.

The refresh also removes the old reason for skipping Muse. Muse is now a build
target, treated as an untrusted transport.

## 6. Decisions needed before building

1. Is the MCP server the right first build, or do you want the OpenCode plugin
   first because it is the harness on this machine?
2. Does the public repo stay this repository, or become a fork with the
   adapters added?
3. For the message seam, which address does the pipeline own: a new Gmail
   account, or the existing one with a filter?
4. Muse is now technically integrable and documented to mix up conversations.
   Do you want the MCP connector built with a strict "no identity leaves the
   machine" rule, or is Muse excluded on that basis?
5. Grok Bot has a documented unapproved-action failure. Per your instruction it
   stays in the plan, built with the submit check as the only path. Confirm that
   is the constraint you want, or tell me to exclude it after all.
6. What is Hermes bot, and what integration surface does it have? It is a
   distinct product from the Hermes agent, it appears in neither research doc,
   and the current refresh did not surface it. I will not guess its seams.
7. How do YouTube and Reddit get fixed? The X lane is now live with the tokens
   you supplied. Reddit is IP-blocked, and the engine's lane timeouts for
   YouTube, Digg, arXiv and Techmeme need a socket-timeout setting. Both are
   recorded in the research refresh as coverage limits worth removing, because
   they were the reason the last pass was HN-and-GitHub only.