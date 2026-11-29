# PLUGIN.md — running this pipeline from any agent

This package is not tied to one agent. It is a CLI plus a set of skill
directories, and anything that can run a subprocess can drive it.

**The invariant, first, because everything else is negotiable**: this
pipeline automates every step up to the submit click and never the click
itself. An application moves to "sent" only after a named human records an
approval in `shared/applications.db`. There is no flag, environment
variable, or agent instruction that bypasses it. `shared/pipeline-rules.md`
Rule 1 is the reasoning; `security/hooks/verify-submit-approval.py` is the
enforcement.

## Install

```
git clone <this repo> && cd job-hunting
python 00-orchestrator/scripts/install-check.py      # must pass before anything runs
cp shared/candidate.yaml.example shared/candidate.yaml   # then fill it in
```

Then apply the migration chain in `README.md` install step 4, in order,
and seed `shared/target-profile.yaml` from its `.template`.

`install-check.py` is the gate. A CRITICAL result means stop: a partial
install does not crash, it produces a pipeline that reads convincingly and
follows no rules.

## What an agent calls

| Task | Command |
|---|---|
| Is this install whole? | `python 00-orchestrator/scripts/install-check.py --json` |
| What needs a human? | `python 00-orchestrator/scripts/approval.py --list` |
| Build the request text | `python 00-orchestrator/scripts/approval.py --request <id>` |
| Record a human decision | `python 00-orchestrator/scripts/approval.py --record <id> --decision approve --by "Name"` |
| May I submit this? | `python security/hooks/verify-submit-approval.py --check <id>` |
| Generate the tailored resume | `python 00-orchestrator/scripts/generate_resume.py --app-id <id> --title-displayed "Title"` |
| Verify one package | `python 08-application-qa/scripts/verify_app_artifacts.py shared/build_artifacts/app_<id>/ --forbidden "<regex>"` |
| The whole sweep | `python 00-orchestrator/scripts/pipeline_processor.py --reconcile` then `--app-id <id>` |

`--check` exits 0 only when an explicit human approval is on record for
that exact application and it has not already been sent. It fails closed:
no row, no decision, unreadable database, or a repeat submit all block.

## The approval loop, channel-independent

The authority is the database row, not whatever carried the request.

1. The pipeline stages an application (artifacts complete, row `staged`).
2. Any channel asks for the request: `approval.py --request <id>`.
3. A human answers. The channel records it: `approval.py --record <id>
   --decision approve|skip --by "Human Name"`.
4. Before pressing submit, the agent calls `verify-submit-approval.py
   --check <id>`.
5. On success, `pipeline_processor.py --app-id <id>` advances the row.

Recording is atomic and NULL-guarded: a second answer cannot silently
replace a human's first one, and an approval can never be recorded for an
application that was already sent.

## Personal vs portable

Portable and committed: every skill, the rules, the schema and migrations,
the scripts, `candidate.yaml.example`.

Personal and gitignored, so a clone is safe to publish:
`shared/candidate.yaml` (identity and contacts), `shared/applications.db`,
`shared/build_artifacts/`, `memory/`, and the raw discovery captures.

`shared/candidate.yaml` is the single source of truth for the career
record. Stage 5 reads it; no name, contact, job or metric is embedded in
code. Delete it and the generator refuses rather than guessing.

## Stage directories

`00-orchestrator` through `24-linkedin-profile-optimizer`, one `SKILL.md`
each. Three of them are the portable surface an unknown agent meets first:
`job-hunting-discovery-scan`, `job-hunting-build-artifacts`,
`job-hunting-artifact-qa`.

## What is deliberately absent

No scheduler, no chat bridge, no browser driver. Those are adapters a host
provides; the pipeline states what it needs and refuses to run when a
piece is missing rather than degrading silently.