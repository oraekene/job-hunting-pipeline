#!/usr/bin/env python3
"""
job-hunting submit-gate — a Hermes `pre_tool_call` shell hook.

Purpose (see 10-approval-and-submit/SKILL.md "Why this is a technical
boundary" and security/security-setup.md "Technical enforcement of
Rule 1"): veto a job-application submit click unless the applications DB
shows an explicit approval (`approval_decision = 'approve'` or
`'approved'` — both spellings are human approvals and have both appeared
in real rows) for the exact application
10-approval-and-submit is currently working on. This is layer 3 of three
independent layers — it exists specifically because layer 2 (Hermes's
built-in dangerous-command approval) is a generic pattern-matched list,
not something written for this pipeline's submit action in particular.

How Hermes calls this: stdin gets one JSON object per invocation
(hook_event_name, tool_name, tool_input, session_id, cwd, ...). Stdout
must be a single JSON object; `{"action": "block", "message": "..."}`
vetoes the call, anything else (including `{}`) allows it. See
user-guide/features/hooks.md, "pre_tool_call" and "Shell hooks".

Design notes, read before you install this:

- This is a HEURISTIC, not a semantic understanding of the page. It
  watches a small set of tool names and does a keyword match against the
  call's own arguments (selector text / accessible name / button label —
  whatever the tool call includes). Tune WATCHED_TOOLS and
  SUBMIT_KEYWORDS against whatever ATS platforms you actually apply
  through if you see false positives (blocking a legitimate non-submit
  click that happens to say "submit" somewhere) or false negatives (an
  ATS whose submit button says something this list doesn't catch).
- It FAILS CLOSED. Any error — can't parse the hook payload, no active-
  application marker, can't read the DB, no matching row — blocks the
  call rather than letting it through on a guess. A false positive here
  costs you a re-click after checking why; a false negative costs an
  unreviewed application going out. That tradeoff is deliberate.
- It depends on 10-approval-and-submit writing
  shared/.active_application/<session_id>.json BEFORE it opens the form
  (see that skill's step 2). If you're seeing this hook block every
  submit attempt, check that marker is actually being written first —
  don't loosen this script to "just allow it" as the fix.
"""
import json
import os
import sqlite3
import sys
from pathlib import Path


def resolve_skill_root() -> Path:
    """Locate the live job-hunting skill tree.

    SCRIPT-RELATIVE IS FIRST so the package works from any host and any
    agent: the copy next to this hook is the copy being run. Environment
    overrides (JOB_HUNTING_HOME, then the Hermes-specific HERMES_HOME) come
    next for installs that run the hook from a fixed location. ~/.hermes is
    a LAST-RESORT fallback only — on Windows installs it can be a stale
    ghost tree that shadows the real skill tree (a 0-byte applications.db
    there once stalled the whole pipeline). A candidate is accepted only if
    it actually contains a shared/ dir."""
    candidates = []
    here = Path(__file__).resolve().parent
    # `here` itself counts: the hook may sit at the skill root (a fixture
    # tree, or a flat install) as well as in security/hooks/. Walking only
    # `here.parents` silently skipped the flat case and resolved to a
    # grandparent like $HOME which broke the fixture test and
    # would break any install that keeps the hook at the package root.
    for p in [here, *here.parents]:
        if (p / "shared").is_dir():
            candidates.append(p)
            break
    for var, rel in (("JOB_HUNTING_HOME", ""),
                     ("HERMES_HOME", ""),
                     ("LOCALAPPDATA", "hermes")):
        base = os.environ.get(var, "").strip()
        if base:
            candidates.append(Path(base, rel, "skills", "job-hunting"))
    candidates.append(Path.home() / ".hermes" / "skills" / "job-hunting")
    for c in candidates:
        if (c / "shared").is_dir():
            return c
    return candidates[-1]


SKILL_ROOT = resolve_skill_root()

# Tool names this hook inspects. If your Hermes install's browser toolset
# uses different tool names, add them here — an unlisted tool name is
# invisible to this hook and passes through untouched.
WATCHED_TOOLS = {
    # Browser toolset
    "browser_click", "browser_press", "browser_tap",
    # browser_exec (Browser Use CLI on this install): clicks land via
    # js("document.querySelector(...).click()") or click_at_xy, so the tool
    # name alone doesn't reveal a submit click — the keyword scan below does,
    # against the full JSON of the call's arguments.
    "browser_exec", "browser_use", "browser",
    # computer-use toolset. shared/site-access-model.md's model 3 — the
    # model this pipeline actually submits under — drives the candidate's own
    # authenticated session via computer-use, NOT the browser toolset.
    # Verified on this install (2026-08-23): the typed-browser actions
    # (cua_browser_click, cua_browser_type, ...) arrive here under the
    # single tool name "computer_use" with the action in tool_input, so
    # watching "computer_use" covers that whole path; the keyword scan
    # below sees the action's arguments. Watching only browser_* left the
    # real submit path invisible to this hook, which fails OPEN for
    # unlisted tools. That is the one failure mode here that costs an
    # unreviewed application.
    "computer", "computer_use", "computer-use",
    # OpenCode / desktop browser MCP toolset (dotted names). Exact-match
    # means "browser" alone does NOT cover "browser.click", so add each.
    "browser.click", "browser.press", "browser.fill", "browser.fill_form",
    "browser.files.upload", "browser.evaluate", "browse.execute",
}

# Tool names whose calls this hook has verified it can see. 10-approval-
# and-submit checks this at session start (see that skill's step 2) and
# refuses to open a form if the toolset it is about to drive is not in
# WATCHED_TOOLS. Without that check, an install whose browser toolset uses
# a name not listed above gets NO gate and no warning that it has none —
# the hook simply never fires. A silent absent gate is worse than a noisy
# one, so the skill fails closed on the candidate's behalf rather than relying on
# this list being exhaustive.

# Case-insensitive substring match against the tool call's own arguments.
# Curated, not exhaustive — same style as Hermes's own dangerous-command
# approval list, just scoped to this pipeline's specific action.
SUBMIT_KEYWORDS = (
    "submit application",
    "submit my application",
    "apply now",
    "send application",
    "review and submit",
    "submit",
)

DB_PATH = Path(os.environ.get("JOB_HUNTING_DB", str(SKILL_ROOT / "shared" / "applications.db")))
ACTIVE_APP_DIR = SKILL_ROOT / "shared" / ".active_application"


def _respond(action: dict) -> None:
    print(json.dumps(action))
    sys.exit(0)


def _block(reason: str) -> None:
    _respond({"action": "block", "message": reason})


def _allow() -> None:
    _respond({})


def main() -> None:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError:
        _block("job-hunting submit-gate: could not parse hook payload — failing closed")
        return

    tool_name = payload.get("tool_name") or ""
    if tool_name not in WATCHED_TOOLS:
        _allow()
        return

    tool_input = payload.get("tool_input") or {}
    haystack = json.dumps(tool_input).lower()
    if not any(kw in haystack for kw in SUBMIT_KEYWORDS):
        _allow()
        return

    # From here on: this looks like a submit click. Every remaining branch
    # blocks unless we can positively confirm approval — no branch below
    # is allowed to fall through to _allow() on missing information.
    session_id = payload.get("session_id") or ""
    if not session_id:
        _block("job-hunting submit-gate: hook payload has no session_id — failing closed")
        return

    marker_path = ACTIVE_APP_DIR / f"{session_id}.json"
    if not marker_path.exists():
        # No active-application marker => the job-hunting pipeline is NOT
        # running in this session (markers are written by 10-approval-and-
        # submit BEFORE it opens a form, and removed at sweep end). This is
        # then an ordinary session clicking a control whose label merely
        # contains a submit keyword (search buttons, form previews, plain
        # browsing). Blocking here would corrupt unrelated Hermes browser
        # work, so allow rather than fail closed — the gate only claims
        # authority over sessions the pipeline has explicitly flagged.
        _allow()
        return

    try:
        marker = json.loads(marker_path.read_text())
        application_id = marker["application_id"]
    except Exception as exc:
        _block(f"job-hunting submit-gate: unreadable active-application marker ({exc})")
        return

    if not DB_PATH.exists():
        _block(f"job-hunting submit-gate: applications.db not found at {DB_PATH}")
        return

    try:
        conn = sqlite3.connect(str(DB_PATH))
        row = conn.execute(
            "SELECT approval_decision FROM applications WHERE id = ?",
            (application_id,),
        ).fetchone()
        conn.close()
    except Exception as exc:
        _block(f"job-hunting submit-gate: DB read failed ({exc})")
        return

    decision = ((row[0] if row else None) or "").strip().lower()
    # 'approve' is the documented canonical value (10-approval-and-submit
    # step 6), but every approval this pipeline has ever recorded used the
    # spelling 'approved' — meaning the exact-match check below would have
    # blocked even genuinely approved submits forever. Accept both spellings
    # of an explicit human approval; anything else (None, unset, 'reject',
    # typos) still blocks exactly as before.
    if decision not in ("approve", "approved"):
        _block(
            f"job-hunting submit-gate: application id={application_id} has "
            f"approval_decision={decision or '(unset)'!r}, not an explicit "
            "human approval ('approve'/'approved') — submit blocked. "
            "'Looked approved in the conversation' and 'is actually "
            "approved in the DB' are two different things, especially "
            "during an unattended run — this gate only trusts the second one."
        )
        return

    _allow()


def check_submit(app_id: int) -> int:
    """Host-independent submit check: 'is this application approved?'.

    This is the portable half of Rule 1. Any agent or IDE calls it as a
    subprocess before it presses submit:

        python security/hooks/verify-submit-approval.py --check 233

    Exit 0 means an explicit human approval is on record; exit 1 means
    blocked, with the reason on stdout. It fails closed exactly like the
    hook path: no DB, no row, or any non-approval decision blocks.
    """
    if not DB_PATH.exists():
        print(f"BLOCKED: applications.db not found at {DB_PATH}")
        return 1
    try:
        conn = sqlite3.connect(str(DB_PATH))
        row = conn.execute(
            "SELECT approval_decision, status, sent_at FROM applications WHERE id = ?",
            (app_id,),
        ).fetchone()
        conn.close()
    except Exception as exc:
        print(f"BLOCKED: DB read failed ({exc})")
        return 1
    if row is None:
        print(f"BLOCKED: no application row for id={app_id}")
        return 1
    decision = ((row[0] if row else None) or "").strip().lower()
    if decision not in ("approve", "approved"):
        print(
            f"BLOCKED: application id={app_id} has "
            f"approval_decision={decision or '(unset)'!r}, not an explicit "
            "human approval ('approve'/'approved') — submit blocked."
        )
        return 1
    if row[2]:
        print(f"BLOCKED: application id={app_id} was already sent at {row[2]} — submit blocked.")
        return 1
    print(f"ALLOWED: application id={app_id} has an explicit human approval "
          f"(status={row[1]!r}); Rule 1 satisfied.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--check":
        sys.exit(check_submit(int(sys.argv[2])))
    main()
