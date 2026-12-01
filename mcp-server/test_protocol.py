#!/usr/bin/env python3
"""MCP protocol test — a real stdio handshake against the running server.

`test_tools.py` proves the tools behave. This proves the server *speaks
MCP*: initialize, tools/list, and tools/call over a real JSON-RPC 2.0
stdio pipe, which is the only thing a host ever does. Importing the
module and calling coroutines proves neither.

    python mcp-server/test_protocol.py
    exit 0 = the protocol works, exit 1 = any step failed
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
SERVER = Path(__file__).resolve().parent / "server.py"
sys.path.insert(0, str(SERVER.parent))

import fixture_db  # noqa: E402

PASS, FAIL = "  ok  ", "FAIL  "
results: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((cond, name))
    print(f"{PASS if cond else FAIL}{name}" + (f"  -- {detail}" if detail and not cond else ""))


class Client:
    """A minimal MCP stdio client: newline-delimited JSON-RPC."""

    def __init__(self, env: dict[str, str] | None = None) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, str(SERVER)],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env={**os.environ, **(env or {})},
        )
        self._id = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        self.proc.stdin.write(json.dumps({
            "jsonrpc": "2.0", "id": self._id, "method": method,
            "params": params or {},
        }) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read() if self.proc.stderr else ""
                raise RuntimeError(f"server closed stdout. stderr: {err[:400]}")
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == self._id:
                return msg

    def notify(self, method: str, params: dict | None = None) -> None:
        self.proc.stdin.write(json.dumps({
            "jsonrpc": "2.0", "method": method, "params": params or {},
        }) + "\n")
        self.proc.stdin.flush()

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.proc.kill()


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="jobhunting-proto."))
    db = tmp / "applications.db"
    # The REAL schema, not a hand-made table. A hand-made one lacks the
    # columns the tools write, which turns a schema bug into a tool failure.
    fixture_db.build(db)
    fixture_db.seed_app(db, 9100)
    fixture_db.seed_contact_detail(db, 9100)
    os.environ["JOB_HUNTING_DB"] = str(db)

    c = Client()
    try:
        # 1. initialize
        r = c.call("initialize", {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "protocol-test", "version": "1.0"},
        })
        res = r.get("result", {})
        check("initialize returns serverInfo",
              "serverInfo" in res and res["serverInfo"].get("name") == "job-hunting",
              json.dumps(r)[:200])
        check("initialize advertises tools capability",
              "tools" in (res.get("capabilities") or {}), json.dumps(res)[:200])
        c.notify("notifications/initialized")

        # 2. tools/list
        r = c.call("tools/list")
        tools = r.get("result", {}).get("tools", [])
        names = {t["name"] for t in tools}
        expected = {
            "install_check", "approval_list", "approval_request",
            "approval_record", "submit_check", "generate_resume",
            "verify_artifacts", "sweep_reconcile", "sweep_claim",
            "sweep_commit", "approval_queue",
        }
        check("tools/list returns all 11 tools", names == expected,
              f"got {sorted(names)}")
        schemas = {t["name"]: t.get("inputSchema") for t in tools}
        check("every tool has an inputSchema",
              all(s and s.get("type") == "object" for s in schemas.values()),
              json.dumps(schemas)[:200])
        descs = {t["name"]: t.get("description", "") for t in tools}
        check("every tool description carries the minimisation clause",
              all("Returns no name, email, phone" in d for d in descs.values()),
              str([n for n, d in descs.items() if "Returns no name" not in d]))
        check("no tool description offers a submit action",
              not any("submit an application" in d.lower() and "no tool" not in d.lower()
                      for d in descs.values()))

        # 3. tools/call — the boundary, end to end over the protocol
        r = c.call("tools/call", {
            "name": "submit_check", "arguments": {"app_id": 9100},
        })
        content = r.get("result", {}).get("content", [])
        text = "\n".join(x.get("text", "") for x in content if isinstance(x, dict))
        check("submit_check blocks with no decision", "BLOCKED" in text, text[:200])

        r = c.call("tools/call", {
            "name": "approval_record",
            "arguments": {"app_id": 9100, "decision": "approve", "by": "Protocol (test)"},
        })
        text = "\n".join(x.get("text", "") for x in
                         r.get("result", {}).get("content", []) if isinstance(x, dict))
        check("approval_record records over the protocol", "RECORDED" in text, text[:200])

        r = c.call("tools/call", {
            "name": "submit_check", "arguments": {"app_id": 9100},
        })
        text = "\n".join(x.get("text", "") for x in
                         r.get("result", {}).get("content", []) if isinstance(x, dict))
        check("submit_check allows after approval", "ALLOWED" in text, text[:200])

        # A second answer must not replace the first, over the protocol too.
        r = c.call("tools/call", {
            "name": "approval_record",
            "arguments": {"app_id": 9100, "decision": "skip", "by": "Other (test)"},
        })
        text = "\n".join(x.get("text", "") for x in
                         r.get("result", {}).get("content", []) if isinstance(x, dict))
        check("approval_record refuses a second answer", "REFUSED" in text, text[:200])

        # A blank human is refused with a readable message, not a stack trace.
        r = c.call("tools/call", {
            "name": "approval_record",
            "arguments": {"app_id": 9101, "decision": "approve", "by": ""},
        })
        text = "\n".join(x.get("text", "") for x in
                         r.get("result", {}).get("content", []) if isinstance(x, dict))
        check("approval_record blocks a blank human", "BLOCKED" in text, text[:200])

        # 4. an unknown tool must be an error, not a silent pass
        r = c.call("tools/call", {"name": "no_such_tool", "arguments": {}})
        check("unknown tool returns a JSON-RPC error",
              "error" in r or "isError" in r.get("result", {}), json.dumps(r)[:200])
    finally:
        c.close()
        shutil.rmtree(tmp, ignore_errors=True)
        os.environ.pop("JOB_HUNTING_DB", None)

    failed = [n for ok, n in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} protocol assertions passed")
    if failed:
        print("FAILED:")
        for n in failed:
            print("  -", n)
        return 1
    print("MCP PROTOCOL OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())