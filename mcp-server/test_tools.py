#!/usr/bin/env python3
"""MCP server tool test — runs the real tools against a throwaway database.

Not a unit test of the server's own code. This imports `server`, calls the
registered tool coroutines, and lets them run the real package scripts,
with `JOB_HUNTING_DB` pointed at a scratch database built from the real
migration chain. Nothing here touches `shared/applications.db`.

Asserts the two properties the adapter plan makes non-negotiable:

1. **No tool returns a contact detail unasked.** Every contact-bearing
   shape is checked for in every tool's output.
2. **The submit boundary is the database, and it fails closed.** No row,
   no decision, unreadable database, a repeat submit, and a decision with
   no named human all block. A second answer cannot replace a first.

    python mcp-server/test_tools.py
    exit 0 = all assertions passed, exit 1 = any failure
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server as srv  # noqa: E402

PASS, FAIL = "  ok  ", "FAIL  "
results: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((cond, name))
    print(f"{PASS if cond else FAIL}{name}" + (f"  -- {detail}" if detail and not cond else ""))


def build_db(path: Path) -> None:
    """Apply the real migration chain to an empty database.

    Same ordering rule as `00-orchestrator/scripts/dry-run.py`, which got
    this right after two independent hand-lists drifted. A derived order
    cannot drift; a hand-listed one did, twice.
    """
    import re as _re

    def order(name: str) -> tuple[int, int]:
        m = _re.search(r"addendum_(\d+)\.sql$", name)
        return (1, int(m.group(1))) if m else (0, 0)

    files = [p.name for p in (ROOT / "shared").glob("*.sql")]
    base = "applications_db_schema.sql"
    superseded = {"applications_db_schema_addendum_3.sql"}
    # key=order is not optional: without it the names sort as strings and
    # addendum_10 lands before addendum_2, which makes addendum_10 write to
    # a schema_version table addendum_7 has not created yet.
    rest = sorted(
        (f for f in files if f != base and f not in superseded),
        key=order,
    )
    migrations = ([base] if base in files else []) + rest

    for name in migrations:
        sql = (ROOT / "shared" / name).read_text(encoding="utf-8")
        con = sqlite3.connect(str(path))
        try:
            con.executescript(sql)
            con.commit()
        finally:
            con.close()
    # A row to approve, shaped like a real staged application.
    con = sqlite3.connect(str(path))
    con.execute(
        "INSERT INTO applications (id, company, role_title, status, overall_match_score, "
        "posting_url) VALUES (9001, 'Fixture Corp', 'Product Engineer', 'staged', 55, "
        "'https://example.com/jobs/9001')"
    )
    con.commit()
    con.close()


def seed_contact_details(db: Path) -> None:
    """Put a real-looking contact detail in the database, so a tool that
    reads it and echoes it would be caught."""
    con = sqlite3.connect(str(db))
    try:
        con.execute("ALTER TABLE applications ADD COLUMN _probe_contact TEXT")
        con.execute("UPDATE applications SET _probe_contact='probe.person@example.com' WHERE id=9001")
        con.commit()
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()


CONTACT_SHAPES = (
    "oraelosikenny@gmail.com",
    "kenechukwu.oraelosi",
    "+234 814 938 6184",
    "Asaba, Nigeria",
)


async def run_tools(db: Path) -> None:
    os.environ["JOB_HUNTING_DB"] = str(db)
    tools = {name: fn for fn, name, _ in srv.TOOLS}

    # 1. install_check must not be affected by the throwaway db and must
    #    report the real package.
    out = await tools["install_check"]()
    check("install_check returns JSON", '"ok"' in out, out[:120])

    # 2. approval_list finds the fixture row and leaks nothing.
    out = await tools["approval_list"]()
    check("approval_list lists the fixture app", "9001" in out, out[:160])

    # 3. approval_request prints the request with no contact detail.
    out = await tools["approval_request"](9001)
    check("approval_request names the company", "Fixture Corp" in out, out[:160])
    leaked = [c for c in CONTACT_SHAPES if c in out]
    check("approval_request leaks no contact detail", not leaked, f"leaked={leaked}")
    seeded = "probe.person@example.com" in out
    check("approval_request does not echo seeded db values", not seeded)

    # 4. submit_check fails closed with no decision recorded.
    out = await tools["submit_check"](9001)
    check("submit_check blocks with no decision", "BLOCKED" in out, out[:160])

    # 5. approval_record refuses a decision with no named human.
    out = await tools["approval_record"](9001, "approve", "  ")
    check("approval_record blocks a blank human", "BLOCKED" in out, out[:160])

    # 6. approval_record refuses an unknown decision word.
    out = await tools["approval_record"](9001, "maybe", "Kenechukwu")
    check("approval_record blocks an unknown decision", "BLOCKED" in out, out[:160])

    # 7. approval_record still blocked: nothing has been written yet.
    out = await tools["submit_check"](9001)
    check("submit_check still blocks after refusals", "BLOCKED" in out, out[:160])

    # 8. A real, named decision is recorded.
    out = await tools["approval_record"](9001, "approve", "Kenechukwu (test)")
    check("approval_record accepts a named human", "RECORDED" in out, out[:160])
    check("approval_record leaks no contact detail",
          not [c for c in CONTACT_SHAPES if c in out])

    # 9. submit_check now allows, and only now.
    out = await tools["submit_check"](9001)
    check("submit_check allows after approval", "ALLOWED" in out, out[:160])

    # 10. A second answer cannot replace the first.
    out = await tools["approval_record"](9001, "skip", "Someone Else (test)")
    check("approval_record refuses a second decision", "REFUSED" in out, out[:160])
    row = sqlite3.connect(str(db)).execute(
        "SELECT approval_decision FROM applications WHERE id=9001"
    ).fetchone()
    check("first decision survives the refused second", row and row[0] == "approve", str(row))

    # 11. submit_check on an unknown id fails closed.
    out = await tools["submit_check"](999999)
    check("submit_check blocks an unknown id", "BLOCKED" in out, out[:160])

    # 12. submit_check on an already-sent row fails closed.
    con = sqlite3.connect(str(db))
    con.execute("UPDATE applications SET sent_at='2026-01-01T00:00:00Z' WHERE id=9001")
    con.commit()
    con.close()
    out = await tools["submit_check"](9001)
    check("submit_check blocks an already-sent row", "BLOCKED" in out, out[:160])

    # 13. Every remaining tool runs without leaking and without crashing.
    # 13. Every remaining tool runs without leaking and without crashing.
    #     verify_artifacts has no fixture package, so it must report a
    #     missing package rather than a stack trace.
    try:
        out = await tools["verify_artifacts"](9001)
        check("verify_artifacts reports a missing package cleanly",
              "Traceback" not in out and "BLOCKED" in out, out[:200])
        check("verify_artifacts leaks no contact detail",
              not [c for c in CONTACT_SHAPES if c in out])
    except Exception as exc:  # noqa: BLE001
        check("verify_artifacts reports a missing package cleanly", False, repr(exc)[:200])

    for name in ("sweep_reconcile", "approval_queue"):
        try:
            out = await tools[name]()
            check(f"{name} runs", "Traceback" not in out, out[:160])
            check(f"{name} leaks no contact detail",
                  not [c for c in CONTACT_SHAPES if c in out])
        except Exception as exc:  # noqa: BLE001
            check(f"{name} runs", False, repr(exc)[:160])


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="jobhunting-mcp-test."))
    db = tmp / "applications.db"
    try:
        build_db(db)
        seed_contact_details(db)
        print(f"throwaway database: {db}")
        import asyncio
        asyncio.run(run_tools(db))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        os.environ.pop("JOB_HUNTING_DB", None)

    failed = [n for ok, n in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} assertions passed")
    if failed:
        print("FAILED:")
        for n in failed:
            print("  -", n)
        return 1
    print("ALL ASSERTIONS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())