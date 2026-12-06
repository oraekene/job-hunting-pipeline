"""Shared throwaway-database builder for the MCP server tests.

Both `test_tools.py` and `test_protocol.py` need a database with the real
schema, because a hand-made table silently lacks the columns the tools
write (`approval_decided_at`, `sent_at`, the gate columns) and the test
then passes a stack trace off as a tool failure.

The ordering rule is the one `00-orchestrator/scripts/dry-run.py` uses,
which got this right after two independent hand-lists drifted. A derived
order cannot drift; a hand-listed one did, twice. The `key=order` is not
optional: without it the names sort as strings and addendum_10 lands
before addendum_2, which makes addendum_10 write to a schema_version
table addendum_7 has not created yet.
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SUPERSEDED = {"applications_db_schema_addendum_3.sql"}


def migration_order(name: str) -> tuple[int, int]:
    m = re.search(r"addendum_(\d+)\.sql$", name)
    return (1, int(m.group(1))) if m else (0, 0)


def migration_chain() -> list[str]:
    """Migrations only, in the order the install applies them.

    The glob is the schema pattern, not `*.sql`. `shared/` also holds ad-hoc
    operational scripts (`insert_application.sql`, `insert_outreach*.sql`)
    which reference columns that do not exist yet and would abort the chain
    at the first one. README install step 4 lists exactly this set.
    """
    files = [
        p.name for p in shared_dir().glob("applications_db_schema*.sql")
    ]
    base = "applications_db_schema.sql"
    rest = sorted(
        (f for f in files if f != base and f not in SUPERSEDED),
        key=migration_order,
    )
    return ([base] if base in files else []) + rest


SHARED_DIR: Path | None = None


def shared_dir() -> Path:
    """The shared/ directory the chain applies against.

    Defaults to this package. A second-candidate install has its own
    shared/, and a proof run must use that one rather than reaching back
    into the original tree, because reaching back would prove nothing about
    the port.
    """
    return SHARED_DIR if SHARED_DIR is not None else (ROOT / "shared")


def build(path: Path) -> None:
    """Apply the real migration chain to an empty database at `path`."""
    for name in migration_chain():
        sql = (shared_dir() / name).read_text(encoding="utf-8")
        con = sqlite3.connect(str(path))
        try:
            con.executescript(sql)
            con.commit()
        finally:
            con.close()


def seed_app(path: Path, app_id: int = 9001) -> None:
    """One staged fixture application, shaped like a real row."""
    con = sqlite3.connect(str(path))
    con.execute(
        "INSERT INTO applications (id, company, role_title, status, "
        "overall_match_score, posting_url) VALUES (?, ?, ?, 'staged', 55, ?)",
        (app_id, "Fixture Corp", "Product Engineer", "https://example.com/jobs/9001"),
    )
    con.commit()
    con.close()


def seed_contact_detail(path: Path, app_id: int = 9001) -> None:
    """Put a real-looking contact detail in the database.

    A tool that reads the row and echoes it would be caught by the test,
    so this has to be a value the scrubber would actually redact rather
    than a placeholder it passes through.
    """
    con = sqlite3.connect(str(path))
    try:
        con.execute("ALTER TABLE applications ADD COLUMN _probe_contact TEXT")
        con.execute(
            "UPDATE applications SET _probe_contact=? WHERE id=?",
            ("probe.person@gmail.com", app_id),
        )
        con.commit()
    except sqlite3.OperationalError:
        pass
    finally:
        con.close()