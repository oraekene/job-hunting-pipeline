#!/usr/bin/env python3
"""Transport-scoping test — the network instance cannot change state.

`test_protocol.py` proves the local server speaks MCP and enforces the
approval boundary. This proves the *other* half of Phase 5: the instance a
remote bot would reach has had its write tools removed at registration, not
filtered at call time.

The distinction matters. A call-time filter is code that can be mis-wired,
forgotten, or bypassed by a tool added later. A tool that was never
registered cannot be called at all: `tools/list` does not advertise it, and
`tools/call` for it returns an error. This test asserts both.

    python mcp-server/test_transport.py
    exit 0 = the boundary holds, exit 1 = any write tool is reachable
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import fixture_db  # noqa: E402
import server as srv  # noqa: E402

PASS, FAIL = "  ok  ", "FAIL  "
results: list[tuple[bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((cond, name))
    print(f"{PASS if cond else FAIL}{name}" + (f"  -- {detail}" if detail and not cond else ""))


WRITE_TOOLS = {"approval_record", "sweep_claim", "sweep_commit",
               "sweep_reconcile", "generate_resume", "verify_artifacts"}
READ_TOOLS = srv.NETWORK_TOOLS


SESSION_ID = {"value": None}


def post(url: str, payload: dict, timeout: float = 30.0) -> dict:
    """POST one JSON-RPC message, carrying the streamable-HTTP session id.

    Two things a naive client gets wrong here. The `initialize` response
    returns an `mcp-session-id` header that every later request must echo,
    and a notification (no `id`) may answer 202 or 400, which urllib raises
    on. Both are handled: the session id is remembered, and a notification
    returns empty rather than raising.
    """
    body = json.dumps(payload).encode("utf-8")
    headers = {"content-type": "application/json",
               "accept": "application/json, text/event-stream"}
    if SESSION_ID["value"]:
        headers["mcp-session-id"] = SESSION_ID["value"]
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sid = resp.headers.get("mcp-session-id")
            if sid:
                SESSION_ID["value"] = sid
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        sid = exc.headers.get("mcp-session-id") if exc.headers else None
        if sid:
            SESSION_ID["value"] = sid
        raw = exc.read().decode("utf-8", "replace")
        if "id" not in payload:
            return {}  # a notification; the status code is not a failure
    for line in raw.splitlines():
        if line.startswith("data: "):
            return json.loads(line[6:])
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {"_raw": raw}


def main() -> int:
    # 1. The network instance simply does not have the write tools.
    net = srv.build_server(network=True)
    declared = {name for _, name, _ in srv.TOOLS}
    missing = WRITE_TOOLS - declared
    check("the local server does declare the write tools",
          not missing, f"missing from TOOLS: {sorted(missing)}")

    leaked = WRITE_TOOLS & set(
        n for n in srv.NETWORK_TOOLS
    )
    check("no write tool is in the network set", not leaked, f"leaked: {sorted(leaked)}")

    # 2. Boot the network instance and ask it over HTTP what it has.
    tmp = Path(tempfile.mkdtemp(prefix="jobhunting-http."))
    db = tmp / "applications.db"
    fixture_db.build(db)
    fixture_db.seed_app(db, 9200)
    fixture_db.seed_contact_detail(db, 9200)
    port = 8791
    env = {**os.environ, "JOB_HUNTING_DB": str(db)}
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "server.py"), "--http",
         "--port", str(port)],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    base = f"http://127.0.0.1:{port}/mcp"
    try:
        # wait for it to accept a TCP connection. The probe must not be a
        # real MCP request: streamable-HTTP needs an initialize before it
        # accepts anything else, so a ping probe would never succeed and the
        # test would report a dead server that is in fact running.
        ready = False
        import socket
        for _ in range(40):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=2):
                    ready = True
                    break
            except OSError:
                time.sleep(0.5)
        check("the HTTP instance accepts connections", ready,
              "never answered on 127.0.0.1:%d" % port)

        if ready:
            r = post(base, {
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26",
                           "capabilities": {},
                           "clientInfo": {"name": "transport-test", "version": "1"}},
            })
            res = r.get("result", {})
            name = (res.get("serverInfo") or {}).get("name")
            check("HTTP instance identifies itself", name == "job-hunting",
                  json.dumps(r)[:200])
            post(base, {"jsonrpc": "2.0", "method": "notifications/initialized",
                        "params": {}})

            r = post(base, {"jsonrpc": "2.0", "id": 2, "method": "tools/list",
                            "params": {}})
            tools = {t["name"] for t in r.get("result", {}).get("tools", [])}
            check("HTTP tools/list returns only the read set",
                  tools == READ_TOOLS, f"got {sorted(tools)}")
            check("HTTP does not advertise approval_record",
                  "approval_record" not in tools)
            check("HTTP does not advertise sweep_commit",
                  "sweep_commit" not in tools)
            check("HTTP does not advertise generate_resume",
                  "generate_resume" not in tools)

            # A write tool must be an error even when a client asks directly.
            r = post(base, {
                "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                "params": {"name": "approval_record",
                           "arguments": {"app_id": 9200, "decision": "approve",
                                         "by": "Attacker (test)"}},
            })
            is_err = "error" in r or (r.get("result") or {}).get("isError")
            check("HTTP rejects a direct approval_record call", bool(is_err),
                  json.dumps(r)[:200])

            r = post(base, {
                "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                "params": {"name": "sweep_commit", "arguments": {"app_id": 9200}},
            })
            is_err = "error" in r or (r.get("result") or {}).get("isError")
            check("HTTP rejects a direct sweep_commit call", bool(is_err),
                  json.dumps(r)[:200])

            # The boundary itself still works over HTTP, and still says no.
            r = post(base, {
                "jsonrpc": "2.0", "id": 5, "method": "tools/call",
                "params": {"name": "submit_check",
                           "arguments": {"app_id": 9200}},
            })
            content = (r.get("result") or {}).get("content", [])
            text = "\n".join(c.get("text", "") for c in content if isinstance(c, dict))
            check("HTTP submit_check still blocks with no approval",
                  "BLOCKED" in text, text[:200])

            # A rejected call must not have written anything.
            row = sqlite3.connect(str(db)).execute(
                "SELECT approval_decision FROM applications WHERE id=9200"
            ).fetchone()
            check("no approval was written by the rejected HTTP call",
                  row is not None and row[0] is None, str(row))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)
        os.environ.pop("JOB_HUNTING_DB", None)

    failed = [n for ok, n in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} transport assertions passed")
    if failed:
        print("FAILED:")
        for n in failed:
            print("  -", n)
        return 1
    print("TRANSPORT BOUNDARY OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())