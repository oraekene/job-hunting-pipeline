# Phase A0 — Portability Inventory (plugin port)

Scope: everything an unknown agent must read or run to operate the pipeline.
Excluded from the work list by design: `.scratch/`, `diagnostics/`,
`control-plane/`, `onboarding/`.

Counts: 127 tracked files name the candidate; 44 tracked files carry absolute
machine paths (`C:\Users\...`); 2 tracked files carry the contact block and
the retracted figures.

## 1. BLOCKING — behaviour, config, or authority

| # | File | Evidence | Why it blocks |
|---|---|---|---|
| B1 | `00-orchestrator/scripts/generate_resume.py` | lines 61–64 embedded name, "Asaba, Nigeria", email, phone | Career record in code. **FIXED in A1**: now reads `shared/candidate.yaml`. |
| B2 | `scratch_build_2026-08-22.py` | lines 121–131 identity block; 187–208, 318–320, 337, 389–390, 408, 410, 460, 478, 524, 532, 550, 670–671, 688 retracted figures | Superseded root-level builder carrying both the contact block and all four retracted claim sets. No file references it. Queued for deletion. |
| B3 | `shared/pipeline-rules.md` Rule 1 | "explicit approval reply from Kenechukwu's paired Telegram account for that specific application" | Approval authority is bound to one person's one channel. Must become an `Approver` interface (A2). |
| B4 | `security/hooks/verify-submit-approval.py` | Hermes `pre_tool_call` hook | Submit guard is a host-specific hook, not a callable contract (A2). |
| B5 | `00-orchestrator/scripts/pipeline_processor.py` | `--mark-approval-pinged` docstring "record the Telegram approval ping timestamp" | State machine assumes the Telegram channel exists. |
| B6 | `cron/register-jobs.py`, `cron/scripts/cron-desired-state.yaml`, `cron/cron-jobs.md`, `control-plane/track-cron-jobs.py` | cron registration against this host's scheduler | Scheduling is an adapter (A2), not core. |
| B7 | 44 files with `C:\Users\rotim\...` | `01-job-discovery/scripts/*.py`, `00-orchestrator/references/sweep-run-lessons.md`, and others | Absolute paths break any other machine and leak the local layout. |
| B8 | `job-hunting-build-artifacts/SKILL.md` lines 31, 34, 54 | fallback "use an existing `app_M` build_artifacts set as BOTH format template AND evidence source" | The fallback silently imports claims from whichever package it picks. Apps 81, 82, 88, 93, 94, 95, 296, 297, 298 still contain the four retracted claim sets, so an offline build can regenerate a retracted claim. |
| B9 | `job-hunting-artifact-qa/SKILL.md` lines 15, 65, 71 | reads `job-hunting/shared/build_artifacts/`, `shared/dynamic-target-calibration.yaml`, `templates/star-story-bank.md` | Rule 0: these live outside the skill's install unit. |

## 2. Install-unit gap (Rule 0) — the A3 work list

Every one of these reads a path that is not inside its own directory:

- `shared/pipeline-rules.md` — declared mandatory by all 28 skills, lives in `shared/`.
- `shared/applications.db`, `shared/target-profile.yaml`, `shared/tier-config.yaml`,
  `shared/dynamic-target-calibration.yaml`, `shared/sources.yaml`.
- `templates/{star-story-bank.md,domain-knowledge.md,career-timeline.md}` — package root.
- `08-application-qa/scripts/verify_app_artifacts.py` — called from `job-hunting-build-artifacts`.
- `04-keyword-analysis/references/keyword-json-schema.md` — called from two other skills.

Documented consequence, on record:
`job-hunting-build-artifacts/references/missing-templates-fallback.md:6` — a delegation
passed `shared/templates/…` instead of `templates/…`, found nothing, and fell back
to artifact files for evidence. The failure mode Rule 0 predicts.

`00-orchestrator/scripts/install-check.py` already verifies the install on demand;
it becomes the hard gate once `shared/` moves inside the package (A3).

## 3. Adapter surface — Hermes-specific, one interface each

| Adapter | Implemented by | Minimal interface |
|---|---|---|
| Approval channel | `10-approval-and-submit/SKILL.md`, `pipeline_processor.py --mark-approval-pinged`, `security/hooks/verify-submit-approval.py` | `request(app) -> decision{approve,edit,skip,note}` + `record(app,decision,at)` |
| Submit guard | `security/hooks/verify-submit-approval.py` (Hermes `pre_tool_call`) | `check(app) -> allowed|blocked(reason)` callable as a CLI subcommand |
| Scheduler | `cron/register-jobs.py`, `cron/scripts/cron-desired-state.yaml`, `control-plane/track-cron-jobs.py` | `schedule(name,cron,command)` / `list()` / `deregister(name)` |
| Notification | Telegram send in `10-approval-and-submit` | `notify(channel,message,attachments)` |
| Agent tool names | `search_files`, `terminal` named in SKILL text | none; prose only, rewritten in A4 |

## 4. COSMETIC — names the person, no behavioural effect

The remaining ~125 files are prose in `SKILL.md` rules, references, changelogs
and CONTEXT.md. They do not block a run for a different candidate, but they are
what an unknown agent reads first, so the three `job-hunting-*` skills and
`shared/pipeline-rules.md` get de-personed in A4. The rest are left alone.

## 5. A2 status (done in this pass)

- `00-orchestrator/scripts/approval.py` added — `--request`, `--record`
  (mandatory `--by`), `--list`, `--check`; atomic and NULL-guarded so a
  second channel cannot overwrite a human's first answer; refuses to
  approve an already-sent application; honours `JOB_HUNTING_DB`.
- `security/hooks/verify-submit-approval.py --check APP_ID` added — the
  same fail-closed decision as a subprocess any agent can call, and it
  also blocks a repeat submit.
- `resolve_skill_root()` fixed: it walked only the hook's parents, so a hook
  at the package root resolved to a grandparent (`C:\Users\<name>`) and read
  the wrong database. Script-relative now precedes `HERMES_HOME`, and the
  hook's own directory counts. `security/hooks/test-submit-gate.py` went
  from 6/8 to 8/8; the pipeline harness stays 18/18.
- Committed as `34687c3`, pushed.

## 6. A3 design (not started — blocked until the six builds land)

`shared/` and `templates/` move inside the package as `jobhunting/shared/`
and `jobhunting/templates/`. Ordered so nothing breaks mid-move:

1. `git mv shared jobhunting/shared` and `git mv templates jobhunting/templates`
   in one commit, with every reference updated in the same commit.
2. `00-orchestrator/scripts/install-check.py` becomes the hard gate: a
   missing `jobhunting/shared/` is a stop, not a warning.
3. The three `job-hunting-*` skills keep their names but read
   `jobhunting/...`, and `shared/pipeline-rules.md` moves to
   `jobhunting/pipeline-rules.md` with every skill's "mandatory reading"
   line repointed.
4. `applications.db` and `build_artifacts/` stay OUT of the public package
   (gitignored); the schema and the numbered migrations ship, the data
   does not.

Risk: 127 files reference these paths. Mitigation: one mechanical commit,
harness plus submit-gate tests green, and `install-check.py` run on a
fresh clone before anything else moves.

## 7. A1 status (done in this pass)

- `shared/candidate.yaml.example` added — tracked, structure only.
- `shared/candidate.yaml` added — real record, gitignored, no retracted figures.
- `00-orchestrator/scripts/generate_resume.py` rewritten to read it; the encoding
  bug that crashed on `resume_match.md` em-dashes is fixed; verified output carries
  the real identity, the four allowed Bank of Agriculture figures, and zero
  retracted claims (18/18 harness cases green).
- `shared/build_artifacts/app_267/tailored_resume.docx` restored byte-identical
  after a test regenerated it; the test now runs against a scratch app id.