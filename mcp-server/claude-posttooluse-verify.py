#!/usr/bin/env python3
"""Claude Code PostToolUse hook — verify an artifact as soon as it is written.

The point of a hook over a skill instruction: this runs with no LLM call.
A skill can be forgotten, skimmed, or reasoned around. A hook fires on the
event, every time, and cannot be argued with.

Behaviour: when a Write, Edit or MultiEdit touches
`shared/build_artifacts/app_<id>/`, run
`08-application-qa/scripts/verify_app_artifacts.py` against that package
immediately and report the result.

Exit 0 when the write was not an artifact, or the artifact verifies.
Exit 2 when the artifact fails verification, which makes Claude Code
surface the failure to the agent rather than letting a bad artifact sit
on disk looking finished.

Read JSON on stdin, as Claude Code hook contract requires:
    {"tool_name": ..., "tool_input": {...}, "tool_response": {...}}

Nothing is submitted by this hook. It reads artifacts and reports.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]

ARTIFACT_RE = re.compile(r"shared[\\/]+build_artifacts[\\/]+app_(\d+)[\\/]+")
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
VERIFY_TIMEOUT = 300


def _paths_from(tool_input: dict) -> list[str]:
    """Every path this tool call touched, in the shapes the tools use."""
    out = []
    for key in ("file_path", "path", "notebook_path"):
        v = tool_input.get(key)
        if isinstance(v, str):
            out.append(v)
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        for e in edits:
            if isinstance(e, dict):
                for key in ("file_path", "path", "notebook_path"):
                    v = e.get(key)
                    if isinstance(v, str):
                        out.append(v)
    return out


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return 0  # not a hook payload; never block on noise

    tool = payload.get("tool_name") or ""
    if tool not in WRITE_TOOLS:
        return 0

    app_ids = set()
    for path in _paths_from(payload.get("tool_input") or {}):
        m = ARTIFACT_RE.search(path)
        if m:
            app_ids.add(m.group(1))
    if not app_ids:
        return 0

    failures = 0
    for app_id in sorted(app_ids):
        pkg = ROOT / "shared" / "build_artifacts" / f"app_{app_id}"
        if not pkg.is_dir():
            print(
                f"[verify] app_{app_id}: no artifact directory yet at "
                f"shared/build_artifacts/app_{app_id}. Nothing to verify.",
                file=sys.stderr,
            )
            continue
        cmd = [
            sys.executable,
            str(ROOT / "08-application-qa" / "scripts" / "verify_app_artifacts.py"),
            str(pkg),
        ]
        try:
            proc = subprocess.run(
                cmd, cwd=str(ROOT), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=VERIFY_TIMEOUT,
                env={**os.environ},
            )
        except subprocess.TimeoutExpired:
            print(f"[verify] app_{app_id}: timed out after {VERIFY_TIMEOUT}s.",
                  file=sys.stderr)
            failures += 1
            continue

        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode == 0:
            print(f"[verify] app_{app_id}: PASS", file=sys.stderr)
            continue

        failures += 1
        print(f"[verify] app_{app_id}: FAILED", file=sys.stderr)
        # The tail is where the summary and the failing checks are.
        lines = [l for l in out.splitlines() if l.strip()]
        print("\n".join(lines[-25:]), file=sys.stderr)

    if failures:
        print(
            f"\n[verify] {failures} artifact package(s) failed verification. "
            "Fix them before this application is staged: a package that "
            "reads convincingly and fails its own checks is worse than a "
            "missing one.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())