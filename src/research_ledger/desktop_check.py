"""Verify local configuration and probe installed stdio tools."""
import json
import os
import tempfile
from pathlib import Path
import subprocess
import sys

from .adapters import generate_client_config


def check(path):
    cfg = json.loads(path.read_text(encoding="utf8"))
    entry = cfg["mcpServers"]["research-ledger"]
    args = entry["args"]
    multi = args[3:4] == ["--multi-project"]
    root = None
    if not multi:
        if args[3:4] != ["--root"] or len(args) < 5:
            raise ValueError("Missing archive mode")
        root = Path(args[4])
        if not root.is_absolute() or not (root / ".research-lab/profile.json").is_file():
            raise ValueError("Missing project profile")
    expected = json.loads(generate_client_config(
        (path.parent / "client.txt").read_text().strip(), project_root=str(root or "."), multi_project=multi, mode="full", with_review=True)["content"])
    target = expected["mcpServers"]["research-ledger"]
    target["command"] = sys.executable
    target["args"][:0] = ["-I", "-m", "research_ledger.mcp_server"]
    if cfg != expected:
        raise ValueError("Local configuration changed. Reinstall to regenerate.")
    requests = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26",
         "capabilities": {}, "clientInfo": {"name": "ledger-check", "version": "1"}}},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    ]
    if multi:
        requests.append({"id": 3, "method": "tools/call", "params": {"name": "binding_status", "arguments": {}}})
    data = "".join(json.dumps({"jsonrpc": "2.0", **req}) + "\n" for req in requests)
    with tempfile.TemporaryDirectory() as registry:
        output = subprocess.check_output(
            [sys.executable, *target["args"]], input=data, encoding="utf8", timeout=30,
            env={**os.environ, "RESEARCH_LEDGER_BINDINGS_DIR": registry},
        )
    init, tools, *extra = map(json.loads, output.splitlines())
    names = {item["name"] for item in tools["result"]["tools"]}
    if "result" not in init or not {"note_open", "review_open"} <= names:
        raise RuntimeError("Incomplete MCP response")
    if multi:
        status = extra[0]["result"]["structuredContent"]
        if not {"binding_status", "binding_resume"} <= names or status["bound"] or status["known_ledgers"]:
            raise RuntimeError("Expected an unbound multi-project server in an isolated registry")
    print(f"Local stdio OK ({len(names)} tools). Client import remains separate.")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
