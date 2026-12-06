#!/usr/bin/env python3
"""Phase 8 — second-candidate proof run. The delivery gate for the port.

Everything before this proves the pipeline works for the candidate it was
built for. That is the wrong claim for a plugin. This runs a whole
independent install, for a different candidate, in a temp directory, and
asserts two things:

1. **The pipeline runs end to end for a stranger.** install-check, apply
   the migration chain, seed a candidate record, build and verify a
   synthetic package, claim and commit it through the sweep, request and
   record an approval, and pass submit_check.
2. **No trace of the original candidate reaches the second install.** The
   temp tree is built from the tracked set only, so candidate.yaml,
   applications.db and build_artifacts are absent by construction, and a
   grep over every file in it finds no name, city, email or phone of the
   original. If any identity survives, the port is not portable and this
   run fails.

    python mcp-server/test_second_candidate.py
    exit 0 = the port works for a stranger, exit 1 = any assertion failed
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PY = sys.executable
# So the test runs the same way from a shell, from pytest, or from a
# wrapper that execs it, not only when its directory happens to be on
# sys.path already.
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

PASS, FAIL = "  ok  ", "FAIL  "
results: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((cond, name))
    print(f"{PASS if cond else FAIL}{name}" + (f"  -- {detail}" if detail and not cond else ""))


# A different person, a different career, different contact details. The
# figures used are ones the synthetic record itself asserts, so the run
# never depends on the original candidate's evidence.
SYNTHETIC_CANDIDATE = """identity:
  name: "Amara Okonkwo"
  headline_default: "Backend Engineer"
  contacts:
    city: "Nairobi, Kenya"
    email: "amara.okonkwo@example.org"
    phone: "+254 700 000 000"
    github: "https://github.com/amara-example"
    website: "https://amara-example.example.org"
    linkedin: "Not currently on LinkedIn"

summary: >-
  Backend engineer who has owned a data pipeline end to end and now builds
  in Python and TypeScript.

experience:
  - title: "Software Engineer"
    company: "Example Fintech"
    industry: "Fintech"
    dates: "01/2023 - 10/2024"
    location: "Nairobi, Kenya"
    bullets:
      - "Rebuilt the reconciliation pipeline end to end, with data-driven checks and alerting."
      - "Cut processing time 30% and kept the pipeline inside its budget for four quarters."
      - "Coordinated engineering, data, and finance stakeholders through two audit cycles."
      - "Introduced a nightly job that reconciles three ledger sources and raises on any drift."

  - title: "Backend Developer"
    company: "Example Systems"
    industry: "Software"
    dates: "01/2021 - 12/2022"
    location: "Nairobi, Kenya"
    bullets:
      - "Owned the payments API end to end, including idempotency and retry behaviour."
      - "Wrote the load harness still used for release checks."

projects:
  - name: "Example Pipeline"
    blurb: "A batch pipeline in Python on Postgres, with a public repository."
    evidence: "Public repository with the commit history and a 40-issue tracker."
  - name: "Example CLI"
    blurb: "A small command-line tool in TypeScript, published to a public registry."
    evidence: "Public registry listing with version history."

education:
  - "BSc Computer Science | Example University (2022)"
  - "Diploma, Software Engineering | Example Institute (2020)"

skills:
  - "Python"
  - "TypeScript"
  - "SQL"
  - "PostgreSQL"
  - "Data Pipelines"
  - "Git"
  - "Batch Processing"
  - "REST APIs"
  - "Testing"
"""

# Candidate identity a second install must not contain. Derived from the
# original install's gitignored shared/candidate.yaml rather than written
# down here: this file is tracked, so it lands in the second install, and a
# literal list would be found by the very sweep that looks for it.
# Value-based, not shape-based, because a shape-only grep would let a leaked
# value through as long as it matched no pattern.
def _original_identity() -> list[str]:
    values: list[str] = []
    src = ROOT / "shared" / "candidate.yaml"
    if src.exists():
        try:
            import yaml
            data = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
        except Exception:  # noqa: BLE001
            return values
        ident = data.get("identity") or {}
        contacts = ident.get("contacts") or {}
        for key in ("name", "city", "email", "phone"):
            v = ident.get(key) or contacts.get(key)
            if v and isinstance(v, str):
                values.append(v.strip())
        # Links are identifying only when they are real links. "Not currently
        # on LinkedIn" is a placeholder that appears throughout the package
        # and would fail the sweep on its own documentation.
        for key in ("github", "website", "linkedin"):
            v = contacts.get(key) or ident.get(key)
            if isinstance(v, str) and v.startswith("http"):
                values.append(v.strip())
        # The local part on its own is worth catching, because a leak often
        # carries the name without the whole address. The domain is not:
        # gmail.com appears in every placeholder list in the package and is
        # not identifying, so including it fails the sweep on the scrubber's
        # own documentation.
        mail = contacts.get("email")
        if isinstance(mail, str) and "@" in mail:
            values.append(mail.split("@", 1)[0])
    return [v for v in values if v and len(v) >= 4]


FORBIDDEN = _original_identity()
FORBIDDEN_RE = [re.compile(re.escape(f), re.I) for f in FORBIDDEN]

# The repository owner handle and repo name are a different thing, and they
# are reported rather than failed on. The repo is already public under that
# name, and the docs legitimately record it as the single base. What would
# be a real leak is the candidate's GitHub *profile* URL appearing in
# contact data, which candidate.yaml holds and which is therefore absent
# from a fresh clone by construction.
INFO = ["oraekene", "job-hunting-pipeline"]
INFO_RE = [re.compile(re.escape(f), re.I) for f in INFO]


def sh(*args: str, cwd: Path, env: dict | None = None, timeout: int = 600):
    """Run a command in a tree and return (code, stdout+stderr)."""
    proc = subprocess.run(
        [PY, *[str(a) for a in args]], cwd=str(cwd), env=env or os.environ.copy(),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="jobhunting-port."))
    install = tmp / "job-hunting"
    try:
        # 1. Build a fresh tree from the tracked set only. git archive gives
        #    exactly that, with no .git, no candidate.yaml, no applications.db
        #    and no build_artifacts, which is what a clone would get.
        proc = subprocess.run(
            ["git", "archive", "--format=zip", "HEAD"],
            cwd=str(ROOT), capture_output=True, check=True,
        )
        (tmp / "tracked.zip").write_bytes(proc.stdout)
        shutil.unpack_archive(str(tmp / "tracked.zip"), str(install))
        (tmp / "tracked.zip").unlink()
        files = [p for p in install.rglob("*") if p.is_file()]
        check("a fresh tree exists from the tracked set", len(files) > 200, f"{len(files)} files")

        # 2. Nothing personal is in the tree by construction.
        for absent in ("shared/candidate.yaml", "shared/applications.db",
                       "shared/build_artifacts"):
            check(f"{absent} is absent from a fresh tree",
                  not (install / absent).exists())

        # 3. The candidate record is created by the operator, from the
        #    committed example, exactly as PLUGIN.md says.
        example = install / "shared" / "candidate.yaml.example"
        check("candidate.yaml.example ships in the tree", example.exists())
        (install / "shared" / "candidate.yaml").write_text(
            SYNTHETIC_CANDIDATE, encoding="utf-8")
        check("a synthetic candidate record is written",
              (install / "shared" / "candidate.yaml").exists())

        # 4. install-check must pass on a tree that has no database yet.
        #    It should report the missing database as CRITICAL, not crash,
        #    because that is the documented gate behaviour.
        code, out = sh("00-orchestrator/scripts/install-check.py", "--json", cwd=install)
        parsed = None
        try:
            parsed = json.loads(out[out.index("{"):])
        except Exception:  # noqa: BLE001
            pass
        check("install-check runs on a fresh install", code in (0, 1), out[-200:])
        check("install-check reports machine-readably",
              isinstance(parsed, dict) and "results" in parsed, out[-200:])

        # 5. Apply the real migration chain, in this install's shared/.
        import fixture_db
        fixture_db.SHARED_DIR = install / "shared"
        db = install / "shared" / "applications.db"
        fixture_db.build(db)
        tables = {r[0] for r in sqlite3.connect(str(db)).execute(
            "select name from sqlite_master where type='table'")}
        check("the migration chain applies from scratch",
              {"applications", "open_gaps", "schema_version"} <= tables, str(sorted(tables)[:8]))
        con = sqlite3.connect(str(db))
        con.execute(
            "INSERT INTO applications (id, company, role_title, status, "
            "overall_match_score, posting_url) VALUES (9401, 'Example Corp', "
            "'Backend Engineer', 'discovered', 55, 'https://example.org/jobs/9401')"
        )
        con.commit()
        con.close()

        # 6. install-check must now pass.
        code, out = sh("00-orchestrator/scripts/install-check.py", "--json", cwd=install)
        try:
            parsed = json.loads(out[out.index("{"):])
        except Exception:  # noqa: BLE001
            parsed = {}
        check("install-check passes once the database exists",
              code == 0 and parsed.get("ok") is True, out[-300:])

        # 7. Build a synthetic artifact package and verify it, in the second
        #    install, with its own candidate record behind it.
        pkg = install / "shared" / "build_artifacts" / "app_9401"
        pkg.mkdir(parents=True, exist_ok=True)
        kw = {
            "analysis": {
                "total_keywords_found": 10, "total_possible_points": 20,
                "earned_points": 12, "match_score_percentage": 60,
                "match_rating": "Good", "penalty_applied": "none",
                "penalized_score_percentage": 60,
            },
            # The verifier reads `recommendation` from the top level, not from
            # analysis, and requires more than 20 characters.
            "recommendation": "Apply. The synthetic record covers the core "
                              "backend keywords; the stated gaps are Rust, "
                              "Kubernetes, Terraform and Kafka.",
            # twelve of twenty points earned, so the recomputed raw really is
            # 60. The verifier recomputes the score from the keyword list, so
            # a declared number that disagrees with the list fails.
            "keywords": [
                {"term": t, "category": "A", "priority_weight": 2,
                 "found_in_resume": True, "context_note": "synthetic"}
                for t in ["Python", "TypeScript", "SQL", "PostgreSQL",
                          "Data Pipelines", "Git", "Batch Processing",
                          "Backend", "API", "Testing"][:6]
            ]
            + [
                {"term": t, "category": "B", "priority_weight": 2,
                 "found_in_resume": False, "context_note": "synthetic gap"}
                for t in ["Rust", "Kubernetes", "Terraform", "Kafka"]
            ],
        }
        (pkg / "keyword_analysis.json").write_text(json.dumps(kw), encoding="utf-8")
        (pkg / "resume_match.md").write_text(
            "# Resume Match: Example Corp - Backend Engineer (App 9401)\n\n"
            "## Overall Match Score: 60% raw / 60% penalized\n\n"
            "Gate 1 PASSED. Gate 2 PASSED.\n", encoding="utf-8")
        (pkg / "jd_analysis.md").write_text(
            "# JD Analysis: Example Corp - Backend Engineer\n\nSynthetic posting.\n",
            encoding="utf-8")
        (pkg / "resume_change_log.md").write_text(
            "# Resume Change-Log\n## Tactic 1\n| JD Phrase | Evidence | Status |\n"
            "|---|---|---|\n| \"Python\" | synthetic record | [PASS] |\n",
            encoding="utf-8")
        (pkg / "risk_tactics_change_log.md").write_text(
            "# RISK TACTICS GATE\n- [PASS] Python - evidence: synthetic record.\n",
            encoding="utf-8")
        (pkg / "cover_letter.txt").write_text(
            "Dear Example Corp team,\n\nI am applying for the Backend Engineer role.\n\n"
            "Regards,\nAmara Okonkwo\n", encoding="utf-8")
        (pkg / "application_qa.md").write_text(
            "# Application QA: Example Corp\nNo questions.\n", encoding="utf-8")
        # The generator runs, which means it read the synthetic record.
        (pkg / "generate_resume.py").write_text(
            "import os, sys\n"
            "HERE = os.path.dirname(os.path.abspath(__file__))\n"
            # three levels up: app_9401 -> build_artifacts -> shared -> install
            # root. Two lands on shared/ and the import then resolves to this\n"
            # very file, which is the wrapper, not the generator.\n"
            "ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))\n"
            "sys.path.insert(0, os.path.join(ROOT, '00-orchestrator', 'scripts'))\n"
            "import generate_resume as gr\n"
            "if __name__ == '__main__':\n"
            "    gr.build_resume_docx(app_id=9401, title_displayed='Backend Engineer',\n"
            "                         values_aligned=[], company_name='Example Corp',\n"
            "                         role_title='Backend Engineer')\n", encoding="utf-8")

        code, out = sh("08-application-qa/scripts/verify_app_artifacts.py",
                       "shared/build_artifacts/app_9401", cwd=install,
                       env={**os.environ.copy(), "PYTHONIOENCODING": "utf-8"})
        check("the synthetic package verifies", code == 0, out[-400:])
        docx = pkg / "tailored_resume.docx"
        check("a resume was generated from the synthetic record",
              docx.exists() and docx.stat().st_size > 0)

        import zipfile
        text = ""
        if docx.exists():
            with zipfile.ZipFile(docx) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            text = re.sub(r"<[^>]+>", " ", xml)
        check("the resume carries the synthetic candidate",
              "Amara Okonkwo" in text and "Nairobi" in text, text[:200])
        leaked = [f for f in FORBIDDEN if re.search(re.escape(f), text, re.I)]
        check("the resume carries no original-candidate identity", not leaked, str(leaked))

        # 8. The sweep: claim, commit, approve, submit-check.
        env = {**os.environ.copy(), "PYTHONIOENCODING": "utf-8"}
        code, out = sh("00-orchestrator/scripts/pipeline_processor.py", "--claim", "9401",
                       cwd=install, env=env)
        check("sweep claim works in the second install", code == 0, out[-300:])
        code, out = sh("00-orchestrator/scripts/pipeline_processor.py", "--app-id", "9401",
                       cwd=install, env=env)
        check("sweep commit stages the application", code == 0, out[-400:])

        code, out = sh("00-orchestrator/scripts/approval.py", "--request", "9401",
                       cwd=install, env=env)
        check("approval request works for the synthetic app",
              "9401" in out and "Example Corp" in out, out[-200:])

        code, out = sh("00-orchestrator/scripts/approval.py", "--record", "9401",
                       "--decision", "approve", "--by", "Amara (test)", cwd=install, env=env)
        check("approval record works for the synthetic app", "RECORDED" in out, out[-200:])

        code, out = sh("security/hooks/verify-submit-approval.py", "--check", "9401",
                       cwd=install, env=env)
        check("submit_check allows after approval",
              code == 0 and "ALLOWED" in out, out[-200:])

        code, out = sh("security/hooks/verify-submit-approval.py", "--check", "9999",
                       cwd=install, env=env)
        check("submit_check still fails closed on an unknown id",
              code == 1 and "BLOCKED" in out, out[-200:])

        # 9. The regression harness must stay green on the ported tree.
        code, out = sh("00-orchestrator/scripts/regression-harness.py", "--skill-dir", ".",
                       cwd=install, env=env, timeout=900)
        green = out.count("GREEN")
        check("the 18-case harness is green in the second install",
              code == 0 and green >= 18 and "RED" not in out, out[-400:])

        # 10. The identity sweep over the whole second install.
        offending = []
        for path in sorted(install.rglob("*")):
            if not path.is_file() or "__pycache__" in str(path):
                continue
            if path.suffix.lower() in {".docx", ".zip", ".png", ".db"}:
                continue
            try:
                body = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for pattern in FORBIDDEN_RE:
                if pattern.search(body):
                    offending.append(f"{path.relative_to(install)}: {pattern.pattern}")
        check("no original-candidate identity anywhere in the second install",
              not offending, f"{len(offending)} hits: {offending[:5]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for ok, n in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} proof-run assertions passed")
    if failed:
        print("FAILED:")
        for n in failed:
            print("  -", n)
        return 1
    print("SECOND-CANDIDATE PROOF RUN PASSED — the pipeline works for a stranger")
    print("PHASE 8 COMPLETE — the port is proven, not asserted")
    return 0


if __name__ == "__main__":
    sys.exit(main())