"""Verify local configuration and probe installed stdio tools."""
import json
from pathlib import Path
import subprocess
import sys

from .adapters import generate_client_config


def check(path):
    cfg = json.loads(path.read_text(encoding="utf8"))
    entry = cfg["mcpServers"]["research-ledger"]
    root = Path(entry["args"][4])
    if not root.is_absolute() or not (root / ".research-lab/profile.json").is_file():
        raise ValueError("Missing project profile")
    expected = json.loads(generate_client_config(
        (path.parent / "client.txt").read_text().strip(), project_root=str(root), mode="full", with_review=True)["content"])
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
    data = "".join(json.dumps({"jsonrpc": "2.0", **req}) + "\n" for req in requests)
    output = subprocess.check_output([sys.executable, *target["args"]], input=data,
                                     encoding="utf8", timeout=30)
    init, tools = map(json.loads, output.splitlines())
    names = {item["name"] for item in tools["result"]["tools"]}
    if "result" not in init or not {"note_open", "review_open"} <= names:
        raise RuntimeError("Incomplete MCP response")
    print(f"Local stdio OK ({len(names)} tools). Client import remains separate.")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
