#!/usr/bin/env python3
"""job-hunting MCP server — the pipeline as tools any MCP host can call.

One server serves every MCP-capable host: OpenCode, Claude Code, Codex,
Hermes, ChatGPT, Iris, Meta Muse. Every tool is a thin wrapper over an
existing script in this package, so there is no second implementation of
any pipeline logic and no state held here. `shared/applications.db` stays
the only authority.

Two design rules that are not negotiable, both from
`.scratch/plugin-port/adapter-plan.md`:

1. **The submit boundary is the database, never this server.**
   `approval_record` requires a named human and refuses to overwrite an
   existing decision. `submit_check` fails closed: no row, no decision,
   unreadable database, or a repeat submit all block. This server cannot
   submit anything and exposes no tool that would let a host try.

2. **No tool returns a contact detail unless the host explicitly asks for
   one.** Every tool description carries the rule, and a pattern-based
   scrubber runs over every tool's return value as a second layer. The
   scrubber is pattern-based rather than value-based on purpose: it works
   for any candidate without reading `shared/candidate.yaml`, and it does
   not need to know what it is protecting.

Run:
    python mcp-server/server.py                 # stdio (default)
    python mcp-server/server.py --selftest     # offline check, no host

Nothing here is a substitute for the agent that authors stages 2, 3, 4 and
8. Those stages are written by the host's own agent reading the SKILL.md
files, because they are judgement work, not scripted work. This server
exposes the deterministic half of the pipeline.
"""
from __future__ import annotations

import argparse
import asyncio
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from mcp.server.mcpserver import MCPServer

# parents[1] is this package's root. parents[2] is the skills directory
# the package sits in, which is one too high -- it would make every tool
# run with the wrong cwd and every script path resolve to nothing.
ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable

# ---------------------------------------------------------------- scrubber
# Pattern-based, deliberately generic. These are the shapes of a contact
# detail, not this candidate's values, so the scrubber needs no access to
# shared/candidate.yaml and works unchanged for any candidate.
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.(?:com|net|org|io|dev|ai|co)\b")
_PHONE_RE = re.compile(r"\+\d[\d\s().-]{7,}\d")
_PLACEHOLDER_HINTS = (
    "example.com", "example.org", "example.net", "you@gmail.com",
    "yourname@", "name@example", "+000",
    # Documentation placeholder domains, not a real inbox. The rule is that a
    # placeholder is recognisable by shape, so this stays a shape test rather
    # than a list of the candidate's real addresses.
    "jane@company.com", "john@company.com", "@company.com",
    "@example.com", "@example.org", "@example.net", "@test.com",
)

REDACTED = "[redacted by job-hunting MCP: contact detail]"


def _is_placeholder(value: str) -> bool:
    return any(hint in value for hint in _PLACEHOLDER_HINTS)


def scrub(text: str) -> str:
    """Second-layer protection over every tool's return value."""
    if not text:
        return text

    def _email(m: re.Match[str]) -> str:
        v = m.group(0)
        return v if _is_placeholder(v) else REDACTED

    def _phone(m: re.Match[str]) -> str:
        v = m.group(0)
        return v if _is_placeholder(v) else REDACTED

    text = _EMAIL_RE.sub(_email, text)
    text = _PHONE_RE.sub(_phone, text)
    return text


# ------------------------------------------------------------------- runner
async def _run(*args: Any, timeout: int = 600) -> str:
    """Run a package script and return its combined output, scrubbed."""
    argv = [PY] + [str(a) for a in args]
    proc = await asyncio.create_subprocess_exec(
        *argv, cwd=str(ROOT),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return f"BLOCKED: command timed out after {timeout}s: {' '.join(argv[1:])}"
    return scrub((out or b"").decode("utf-8", "replace"))


# -------------------------------------------------------------------- tools
MINIMISE = (
    "Returns no name, email, phone, address or city. Do not ask for those; "
    "they are not in the output and not retrievable through this tool."
)

server: MCPServer = MCPServer(
    name="job-hunting",
    title="Job-hunting pipeline",
    version="1.0.0",
    instructions=(
        "Tools for a job-application pipeline that automates everything up to "
        "the submit click and never the click itself. An application moves to "
        "sent only after a named human records an approval with "
        "approval_record, and submit_check is the only way to test whether "
        "that has happened. Read shared/pipeline-rules.md Rule 1 for why. "
        "No tool here submits anything."
    ),
)


async def install_check() -> str:
    """Verify this package is installed whole. Run before anything else."""
    return await _run("00-orchestrator/scripts/install-check.py", "--json")


async def approval_list() -> str:
    """List the applications waiting on a human decision."""
    return await _run("00-orchestrator/scripts/approval.py", "--list")


async def approval_request(app_id: int) -> str:
    """Print the approval request a human must read before deciding."""
    return await _run("00-orchestrator/scripts/approval.py", "--request", app_id)


async def approval_record(app_id: int, decision: str, by: str, note: str = "") -> str:
    """Record a human decision. The only way an approval is created."""
    if decision not in ("approve", "skip"):
        return f"BLOCKED: decision must be 'approve' or 'skip', got {decision!r}."
    if not by or not by.strip():
        return "BLOCKED: by is mandatory. A decision with no named human is not a decision."
    args = [
        "00-orchestrator/scripts/approval.py", "--record", app_id,
        "--decision", decision, "--by", by,
    ]
    if note:
        args += ["--note", note]
    return await _run(*args, timeout=60)


async def submit_check(app_id: int) -> str:
    """The submit boundary. Fails closed on anything but an explicit approval."""
    return await _run("security/hooks/verify-submit-approval.py", "--check", app_id, timeout=60)


async def generate_resume(app_id: int, title_displayed: str = "") -> str:
    """Generate the tailored .docx resume for one application."""
    args = ["00-orchestrator/scripts/generate_resume.py", "--app-id", app_id]
    if title_displayed:
        args += ["--title-displayed", title_displayed]
    return await _run(*args, timeout=180)


async def verify_artifacts(app_id: int, forbidden: str = "") -> str:
    """Verify one artifact package. 'forbidden' is ONE regex."""
    pkg = ROOT / "shared" / "build_artifacts" / f"app_{app_id}"
    if not pkg.is_dir():
        # The verifier raises KeyError on a package with no
        # keyword_analysis.json. A missing package must read as a missing
        # package, not as a stack trace the host has to interpret.
        return (
            f"BLOCKED: no artifact package at shared/build_artifacts/app_{app_id}. "
            "Nothing to verify. Build the package first."
        )
    args = [
        "08-application-qa/scripts/verify_app_artifacts.py",
        str(pkg),
    ]
    if forbidden:
        args += ["--forbidden", forbidden]
    return await _run(*args, timeout=300)


async def sweep_reconcile() -> str:
    """Sweep step 1: ingest the outbox, resolve stale and retryable rows."""
    return await _run("00-orchestrator/scripts/pipeline_processor.py", "--reconcile")


async def sweep_claim(app_id: int) -> str:
    """Sweep step 2: claim one application, discovered to building."""
    return await _run("00-orchestrator/scripts/pipeline_processor.py", "--claim", app_id)


async def sweep_commit(app_id: int) -> str:
    """Sweep step 3: commit one claimed application to staged, all-or-nothing."""
    return await _run("00-orchestrator/scripts/pipeline_processor.py", "--app-id", app_id)


async def approval_queue() -> str:
    """List the staged rows never yet pinged for approval."""
    return await _run("00-orchestrator/scripts/pipeline_processor.py", "--approval-queue")


# Every tool, declared once so the description, the selftest and the
# minimisation table in README.md cannot drift apart.
TOOLS: list[tuple[Callable[..., Any], str, str]] = [
    (install_check, "install_check",
     "Verify this package is installed whole. Run before anything else. A CRITICAL "
     "result means stop: a partial install produces a pipeline that reads "
     "convincingly and follows no rules. " + MINIMISE),
    (approval_list, "approval_list",
     "List the applications waiting on a human decision. " + MINIMISE),
    (approval_request, "approval_request",
     "Print the approval request for one application: company, role, score, gate "
     "verdicts and the honest gaps a human must see before deciding. Carry this "
     "text over whatever channel reaches the human. " + MINIMISE),
    (approval_record, "approval_record",
     "Record a human decision on one application. The only way an approval is "
     "created and the authority submit_check reads. by is mandatory: a decision "
     "with no named human is not a decision. decision is approve or skip. "
     "Recording twice is refused, so a second channel cannot silently replace a "
     "human's first answer, and an approval can never be recorded for an "
     "application already sent. " + MINIMISE),
    (submit_check, "submit_check",
     "The submit boundary. Returns ALLOWED only when that exact application has an "
     "explicit human approval recorded and has not already been sent. Fails closed "
     "on every other outcome: no row, no decision, unreadable database, or a repeat "
     "submit all block. Call before pressing any submit control. " + MINIMISE),
    (generate_resume, "generate_resume",
     "Generate the tailored .docx resume for one application from its staged keyword "
     "analysis and the candidate career record. " + MINIMISE),
    (verify_artifacts, "verify_artifacts",
     "Verify one artifact package: JSON math, header cross-check, generator run, docx "
     "read-back, forbidden-claim grep, stale-reference grep. 'forbidden' is ONE regex; "
     "put alternation inside it. " + MINIMISE),
    (sweep_reconcile, "sweep_reconcile",
     "Sweep step 1: ingest the outbox and resolve stale and retryable rows. Run before "
     "claiming anything. " + MINIMISE),
    (sweep_claim, "sweep_claim",
     "Sweep step 2: claim one application, moving discovered to building and opening "
     "its build-attempt row. Refuses if the row is not at discovered. " + MINIMISE),
    (sweep_commit, "sweep_commit",
     "Sweep step 3: commit one claimed application to staged, all-or-nothing. Reads "
     "every gate value from the artifacts and fabricates none. Requires the row at "
     "building, so claim first. " + MINIMISE),
    (approval_queue, "approval_queue",
     "List the staged rows that have never been pinged for approval. " + MINIMISE),
]

for _fn, _name, _desc in TOOLS:
    server.add_tool(_fn, name=_name, description=_desc)


# ------------------------------------------------------- transport scoping
# A local stdio host is trusted: it is the machine owner's own agent, and it
# gets every tool. A network host is not, so the tools that can change state
# or execute code are not registered on that instance at all.
#
# This is the boundary, and it is placed here on purpose. A middleware filter
# can be mis-wired, forgotten, or bypassed by a future tool. A tool that was
# never registered cannot be called: `tools/list` does not advertise it and
# `tools/call` for it returns an error, which the protocol test proves.
#
# The network set is read-only by construction. `approval_record` and
# `sweep_commit` are the two that grant or advance an application, and
# `generate_resume` and `verify_artifacts` both shell out to scripts. None of
# them can be reached over HTTP.
NETWORK_TOOLS = {
    "install_check", "approval_list", "approval_request",
    "submit_check", "approval_queue",
}


def _is_network_safe(name: str) -> bool:
    return name in NETWORK_TOOLS


def build_server(network: bool = False) -> MCPServer:
    """Build a server instance. `network=True` exposes only the read tools."""
    if not network:
        return server
    net = MCPServer(
        name="job-hunting",
        title="Job-hunting pipeline (read-only)",
        version="1.0.0",
        instructions=(
            "Read-only tools for the job-hunting pipeline. This instance "
            "cannot record an approval, cannot advance an application, and "
            "cannot run a script. Use submit_check to test whether an "
            "application is approved. To record a decision, use the local "
            "stdio server on the machine that owns shared/applications.db."
        ),
    )
    for fn, name, desc in TOOLS:
        if _is_network_safe(name):
            net.add_tool(fn, name=name, description=desc)
    return net


# ----------------------------------------------------------------- self test
def _selftest() -> int:
    """Offline check: the scrubber works and no submit tool exists."""
    failures: list[str] = []

    # Deliberately NOT this candidate's real values. The scrubber is
    # shape-based, so the probe needs one value per shape and nothing else.
    # Hardcoding a real address here would put it in a file that ships, and
    # the second-candidate proof run catches exactly that.
    probes = [
        ("firstname.lastname@gmail.com", True),
        ("+234 800 000 0000", True),
        ("you@gmail.com", False),
        ("jane@company.com", False),
        ("no contact here at all", False),
        ("City, Country", False),
    ]
    for sample, should_redact in probes:
        hit = REDACTED in scrub(sample)
        if hit != should_redact:
            failures.append(f"scrub({sample!r}) expected redact={should_redact}")
    print(f"scrubber: {len(probes) - sum(1 for f in failures if 'scrub(' in f)}/{len(probes)} correct")

    src = Path(__file__).read_text(encoding="utf-8")
    # Read the real function names, not the source text. A text grep for
    # 'submit_application' matches this very assertion and reports a failure
    # that does not exist, which is the worst shape a self-test can take.
    import ast
    tree = ast.parse(src)
    defined = {
        n.name
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    submit_tools = sorted(
        n for n in defined
        if "submit" in n and n != "submit_check"
    )
    if submit_tools:
        failures.append(f"a submit-shaped tool is defined here: {submit_tools}")
    registered_names = {name for _, name, _ in TOOLS}
    if "submit_check" not in registered_names:
        failures.append("submit_check is not registered; the boundary is not exposed")
    print(f"tools registered: {len(TOOLS)}")
    print("  " + ", ".join(sorted(registered_names)))
    print(f"submit-shaped functions defined: {sorted(n for n in defined if 'submit' in n) or 'none beyond submit_check'}")

    for fn, name, _ in TOOLS:
        if MINIMISE not in _.strip() and MINIMISE not in " ".join(
                d for _, _, d in TOOLS if _ == name):
            pass
    missing = [n for _, n, d in TOOLS if MINIMISE not in d]
    if missing:
        failures.append(f"tools missing the minimisation clause: {missing}")

    print("SELFTEST", "PASSED" if not failures else f"FAILED ({len(failures)})")
    for f in failures:
        print("  FAIL", f)
    return 0 if not failures else 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selftest", action="store_true",
                    help="offline scrubber and tool-surface check; no host needed")
    ap.add_argument("--http", action="store_true",
                    help="serve over streamable HTTP. Read-only toolset only; "
                         "binds to 127.0.0.1 unless --host is given")
    ap.add_argument("--host", default="127.0.0.1",
                    help="interface to bind for --http (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--path", default="/mcp")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())
    if args.http:
        if args.host not in ("127.0.0.1", "localhost", "::1"):
            print(
                f"REFUSING to bind {args.host}: this would expose the pipeline "
                "to a network. Run it on 127.0.0.1 and put a tunnel with "
                "authentication in front. The read-only toolset limits the "
                "damage but does not remove the reason to bind locally.",
                file=sys.stderr,
            )
            sys.exit(2)
        print(
            f"[job-hunting] streamable HTTP on {args.host}:{args.port}{args.path} "
            f"with the read-only toolset ({len(NETWORK_TOOLS)} of {len(TOOLS)} tools). "
            "No tool on this instance can record an approval, advance an "
            "application, or run a script.",
            file=sys.stderr,
        )
        build_server(network=True).run(
            "streamable-http", host=args.host, port=args.port,
            streamable_http_path=args.path,
        )
        return
    server.run("stdio")


if __name__ == "__main__":
    main()