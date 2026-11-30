# Job-Hunting Pipeline — Hard Rules

These rules sit above every skill in `job-hunting/`. No skill, cron job, or
self-improvement update may override them. If a skill's instructions ever
conflict with this file, this file wins.

## Rule 0 — This package installs whole, or it does not work

Every skill in this package declares `shared/pipeline-rules.md` as
mandatory reading, and `shared/` deliberately sits outside every skill
directory so that one copy of the rules governs all of them rather than
23 copies drifting apart.

The cost of that choice: **`shared/` is not part of any skill's install
unit.** `hermes skills install job-hunting-discovery` brings the skill
and none of the rules it declares it must follow. The same applies to
`shared/applications.db`, `shared/target-profile.yaml`, and every
template the pipeline reads.

So: install the whole `job-hunting/` folder, or nothing here holds. A
partial install does not fail loudly — it produces a skill that reads
convincingly and has no rules file, no database, and no profile behind
it. That is a worse failure than a crash, which is why this is Rule 0
rather than a note in the README.

`00-orchestrator`'s install self-check
(`00-orchestrator/scripts/install-check.py`)
verifies this on demand and at first run of any session. If it reports a
missing `shared/` file, stop and fix the install before running anything
else in the pipeline.

## Rule 1 — Nothing is submitted without a human click

Every skill in this pipeline may search, parse, score, draft, rewrite,
fill in a web form, and stage output. **None of them may press submit,
send an email, or send a message to a recruiter.** The only step that
moves an application from "staged" to "sent" is the one a named human has
explicitly approved for that specific application.

The authority is the record, not the channel. Whatever carried the
request — Telegram, a CLI prompt, a chat bridge, a file — the decision
lands in `shared/applications.db` via
`00-orchestrator/scripts/approval.py --record`, with the deciding human's
name attached. An approval with no named human is not an approval.
`10-approval-and-submit` submits only for rows carrying one, and the
enforcement check is channel-independent:

    python security/hooks/verify-submit-approval.py --check <id>

It exits 0 only when that exact application has an explicit human approval
and has not already been sent, and it fails closed on every other outcome.

This is enforced three ways, not one:
- **Procedurally**: every other skill's output ends in a "STAGED — awaiting
  approval" state, never a "SENT" state.
- **By contract**: the record above is the only authority, so no agent can
  inherit an approval from "it looked approved in the conversation".
- **Technically**: the submit-guate hook and the `--check` subcommand both
  read the database rather than the conversation, so even if a skill's logic
  had a bug, the boundary itself stops the click.

## Rule 2 — No claim goes out without evidence, by default

Any tactic that changes what the resume or cover letter *says happened*
(exact-phrase mirroring, CV title matching, skills added from "transferable
context") must run through `09-risk-tactics-gate` first and must cite the
specific line in the candidate's base resume, portfolio, or STAR story bank that
supports it. If no evidence exists, the tactic is not applied — the gap is
flagged for the human instead of papered over.

**This rule's strictness is one explicit, confirmed setting — `fidelity_mode`
in `shared/target-profile.yaml` — not a silent per-skill judgment call.**
`09-risk-tactics-gate` reads that setting and branches its fail-handling
accordingly (`strict` / `balanced` / `embellish` — see that skill's own
"Fidelity mode" section for exactly what each does). `strict` is the
default, is what every existing description in this file assumes unless
stated otherwise, and is what a fresh install ships with until the candidate
explicitly confirms a different value through `07-context-architect`
Phase 0.5 — the same confirm-before-write discipline Rule 5 already
requires for every other target-profile fact. No skill may set or change
`fidelity_mode` on its own; it changes exactly like any other target-profile
fact does.

## Rule 3 — Rate limits apply to staging, not sending

Daily volume settings (see `README.md`) cap how many application packages
`01-job-discovery` through `09-risk-tactics-gate` are allowed to *prepare*
per day. They are meaningless as a cap on sending, because nothing sends
itself. This is deliberate — see the note in `README.md` on why this
system is not designed to be resold as a submission-volume product.

## Rule 4 — Every outcome gets logged, good or bad

`11-analytics-and-learning` logs every staged application, every approval/
reject decision, and every downstream outcome the candidate reports (response,
rejection, interview, offer). No skill may skip logging to save time or
because the outcome was a rejection. The self-improvement loop is only as
honest as this data.

## Rule 5 — Memory holds facts, not fabrications

`07-context-architect` is the only skill allowed to write new facts into
`MEMORY.md` / `USER.md` / the STAR story bank, and only after the candidate
confirms them in the interview loop. Other skills may *read* memory but
never invent and persist a "fact" about the candidate's career on their own.

**This is a hard boundary, not a soft default** — `09-risk-tactics-gate`
does not get an exception for flagging gaps. Its `Fail handling` writes go
to the `open_gaps` table in `shared/applications_db_schema.sql`, not to
`MEMORY.md`, specifically so this rule never has to bend for an
unattended cron write. `07-context-architect` reads `open_gaps` at the
start of every run the same way it always read `MEMORY.md`'s "Open gaps"
section — the worklist moved, the discipline didn't. See
`09-risk-tactics-gate/SKILL.md`'s "Fail handling" section and
`07-context-architect/SKILL.md`'s "When to re-run" section for the
mechanics on each side.

## Rule 5b — A live draft must quote its source line

An answer that is not already in memory may still be drafted at answer time
from the raw evidence folder (`%USERPROFILE%\Videos\personal_context`), and
that is not a Rule 5 violation, because nothing durable is being written. The
draft may leave the machine only if it carries the exact source line it
relied on, quoted with its file or note name, and that line is not one of the
conflicts already ruled out in `memory/SOURCES.md`.

That requirement is the whole check. It replaces the older, narrower wording
in `09-risk-tactics-gate/SKILL.md` that a claim had to match "a specific line
in the base resume, portfolio, or STAR bank". The risk this rule exists to
stop is not inaccuracy, because a live reader can produce a confident false
number as easily as the old AI-written template produced NGN 2.3M. The risk
is a claim with no traceable source, which nobody can check in seconds.

A live draft may not pull from `context 2`, `context 3`, or anything else
marked sensitive in `memory/personal-context.md`, and it may not use
`cold-email/` material, which the evidence folder excludes by its own rule.
Hardship material never goes to an employer.

## Rule 5c — Promote a live draft when the question repeats

When a live draft works and the same question turns up again, the answer is
promoted into `memory/star-story-bank.md` for a narrative question or
`memory/answer-facts.md` for a factual one. `07-context-architect` does that
write, and only after the candidate confirms it. The promoted answer then
becomes the stored one that every later application reuses.

The corpus says which questions repeat. In the 379-question live bank one
clearance question appears 64 times across postings, a work-authorisation
question 30 times, a degree-classification question 26 times, and questions
that appear at more than one company sit in the same cluster. A repeated
question is a question worth storing, and the stored version is what stops
the story drifting between applications months apart.
