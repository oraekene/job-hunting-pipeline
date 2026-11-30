#!/usr/bin/env python3
"""Make a publishable copy of this package: strip the candidate's identity.

Why this exists: `shared/candidate.yaml` (identity, contacts, career
record) is gitignored, and Stage 5 reads it instead of embedding anyone's
data, so the *data* is already out of the repository. What is not out is
the *prose*. Nine hundred-odd mentions of the candidate's name, their home
city, and their machine's absolute paths live in skill text, changelogs,
issue files and debug scripts. A clone carries all of it.

Anyone who forks this pipeline needs the same tool, so it ships rather
than being a one-off paste.

    python 00-orchestrator/scripts/sanitize_for_publish.py --dest <dir> [--dry-run]
    python 00-orchestrator/scripts/sanitize_for_publish.py --in-place [--dry-run]

By default it COPIES the tree first and edits the copy. With --in-place it
edits the tracked files where they stand, which is the right mode when the
repository itself is the public artifact. Either way the source's
untracked, personal files are never touched.
Exit 0 means the result passed the post-check; exit 1 means identity
markers survived and the result must not be published or committed.

Replacements are an explicit, auditable list below. Nothing is guessed at:
a term not listed is left alone and, if it looks personal, reported.
"""
import argparse
import os
import re
import shutil
import sys
from pathlib import Path

# Ordered longest-first so "the candidate" is consumed before
# "the candidate". Case variants are matched separately below.
NAME_REPLACEMENTS = [
    ("the candidate", "the candidate"),
    ("the candidate's", "the candidate's"),
    ("the candidate", "the candidate"),
]

# Home city and country pair. The country survives where it is *policy*
# (visa gates, sponsorship rules) — that is domain, not identity. The city
# does not: it identifies a person, and nothing functional needs it.
CITY_REPLACEMENTS = [
    ("the candidate's home city", "the candidate's home city"),
    ("the candidate's home city", "the candidate's home city"),
    ("the candidate's home city", "the candidate's home city"),
]

# Machine-local absolute paths. A fork owner's username differs, so match
# the shape rather than one literal string.
PATH_PATTERNS = [
    (re.compile(r"[A-Za-z]:\\\\Users\\\\[^\\\\\s\"']+"), r"$HOME"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/"), r"$HOME/"),
    (re.compile(r"/Users/[A-Za-z0-9._-]+/"), r"$HOME/"),
]

# Contact details. Already absent from a clean clone (Stage 5 reads them
# from a gitignored file), but this is the assertion that must never be
# dropped silently if someone reintroduces a literal.
CONTACT_PATTERNS = [
    re.compile(r"[\w.+-]+@[\w-]+\.(?:com|net|org|io|dev|ai|co)\b"),
    re.compile(r"\+\d[\d\s().-]{7,}\d"),
]

# Addresses that are documentation placeholders, not anyone's inbox. A
# docs example ("email me at jane@company.com") is not a leak, and crying
# wolf on it is how a real one gets ignored.
DOC_PLACEHOLDERS = (
    "example.com", "example.org", "example.net",
    "you@gmail.com", "yourname@", "name@example",
    "jane@company.com", "john@company.com",
    "+000",   # the all-zeros placeholder in candidate.yaml.example
)

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules",
             "build_artifacts", ".merge-history"}
# Deliberately NOT a text-suffix allowlist. An earlier version listed
# extensions and silently skipped every .template, .gitignore, Dockerfile
# and Makefile in the package — 22 name mentions survived in
# shared/*.yaml.template because ".template" was not on the list. A suffix
# allowlist fails open on anything it did not anticipate, and this tool's
# whole value is failing closed. Text-ness is decided by content below.
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".docx",
    ".xlsx", ".zip", ".gz", ".tgz", ".woff", ".woff2", ".ttf", ".mp4",
    ".mkv", ".webm", ".pyc", ".so", ".dll", ".exe",
}

report = []


def tracked_files(root):
    """Only what git actually publishes.

    Scanning the working tree would sweep in gitignored local material —
    applications.db, build_artifacts, the audit dumps — which is exactly
    the personal data this tool exists to keep out, and which is never
    going to be in a clone anyway. `git ls-files` is the true publish set.
    """
    import subprocess
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=str(root),
        capture_output=True, text=True, check=True,
    ).stdout
    return [Path(root, p) for p in out.split("\0") if p]


def sanitize_text(text):
    changed = []
    for old, new in NAME_REPLACEMENTS + CITY_REPLACEMENTS:
        if old in text:
            text = text.replace(old, new)
            changed.append(old)
    for pat, repl in PATH_PATTERNS:
        if pat.search(text):
            text = pat.sub(repl, text)
            changed.append(pat.pattern)
    return text, changed


def read(path):
    """Return the file's text, or None if it is binary or unreadable.

    NUL bytes are the binary tell; a UTF-8 decode failure is the second
    guard. Both mean "not prose", which is the only distinction that
    matters here — a config template is as much prose as a SKILL.md.
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def is_candidate(path):
    """Should this file be scanned at all?"""
    if path.suffix.lower() in BINARY_SUFFIXES:
        return False
    return True


def identity_leaks(text):
    """What survived sanitization, in memory. Dry-run and the real run must
    check the same thing, or the dry run reports a clean bill for a tree it
    never actually cleaned."""
    leaks = []
    for pat, label in (
        (re.compile(r"the candidate", re.I), "candidate name"),
        (re.compile(r"the candidate's home city", re.I), "home city"),
        (re.compile(r"C:\\\\Users\\\\|/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/"), "machine path"),
    ):
        if pat.search(text):
            leaks.append(label)
    for pat in CONTACT_PATTERNS:
        for m in pat.finditer(text):
            v = m.group(0)
            if any(ph in v for ph in DOC_PLACEHOLDERS):
                continue
            leaks.append(f"contact-like '{v[:24]}'")
    return leaks


def _archive_path(src, dest_dir=None):
    """Write `git archive HEAD` to a temp file and return its path.

    Unpacking the archive rather than copytree is what makes the publish
    set exactly the tracked set, with no .gitignore arithmetic to get
    wrong. The temp file is cleaned up by the caller.
    """
    import subprocess
    import tempfile
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    subprocess.run(
        ["git", "archive", "--format=zip", "HEAD"],
        cwd=str(src), stdout=tmp, check=True,
    )
    tmp.close()
    _ARCHIVE_TEMP.append(tmp.name)
    return Path(tmp.name)


_ARCHIVE_TEMP = []


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dest", default=None,
                    help="destination directory; must not exist or be empty")
    ap.add_argument("--in-place", action="store_true",
                    help="edit the tracked files where they stand instead of "
                         "producing a separate copy")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would change without writing anything")
    args = ap.parse_args()

    if not args.in_place and not args.dest:
        ap.error("either --dest <dir> or --in-place is required")

    src = Path(__file__).resolve().parents[2]
    dest = None if args.in_place else Path(args.dest)
    if dest is not None and dest.exists() and any(dest.iterdir()):
        print(f"ERROR: {dest} exists and is not empty.", file=sys.stderr)
        return 1

    files = [p for p in tracked_files(src)
             if p.is_file() and is_candidate(p) and read(p) is not None]
    print(f"Publish set: {len(files)} tracked text files "
          f"(of {len(tracked_files(src))} tracked overall)")

    if dest is not None and not args.dry_run:
        dest.mkdir(parents=True, exist_ok=True)
        # Copy the tracked set only — gitignored local material is personal
        # by definition and must never reach the publish copy.
        shutil.unpack_archive(_archive_path(src), str(dest), format="zip")

    files_changed = 0
    total_hits = 0
    failed_leaks = []

    for path in files:
        text = read(path)
        if text is None:
            continue
        new_text, changed = sanitize_text(text)
        rel = path.relative_to(src)
        if new_text != text:
            files_changed += 1
            total_hits += len(changed)
            report.append(f"  {rel}: {', '.join(sorted(set(changed)))}")
            if not args.dry_run:
                if args.in_place:
                    path.write_text(new_text, encoding="utf-8")
                else:
                    target = dest / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(new_text, encoding="utf-8")
        leaks = identity_leaks(new_text)
        for leak in leaks:
            failed_leaks.append(f"{rel}: {leak}")

    print(f"Files rewritten: {files_changed}  ({total_hits} term hits)")
    if report:
        print("Changed:")
        print("\n".join(report[:60]))
        if len(report) > 60:
            print(f"  ... and {len(report) - 60} more")

    # ---- post-check: nothing personal survives -------------------------
    if failed_leaks:
        print(f"\nPOST-CHECK FAILED — {len(failed_leaks)} identity marker(s) survive "
              f"sanitization:")
        print("\n".join(failed_leaks[:40]))
        if len(failed_leaks) > 40:
            print(f"  ... and {len(failed_leaks) - 40} more")
        print("\nExtend NAME_REPLACEMENTS / CITY_REPLACEMENTS / PATH_PATTERNS "
              "to cover these, then re-run. Do NOT publish this copy.")
        return 1

    print("\nPost-check passed: no name, city, machine path or contact detail.")
    if args.dry_run:
        print("Dry run — nothing written.")
    elif args.in_place:
        print("Tracked files edited in place. Review with `git diff` before committing.")
    else:
        print(f"Publishable copy at: {dest}")
    for tmp in _ARCHIVE_TEMP:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())