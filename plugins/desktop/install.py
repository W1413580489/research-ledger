"""Offline local installer. No host settings are modified."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "check", "uninstall"])
    parser.add_argument("project", nargs="?", type=Path, help="Existing archive (legacy fixed-root syntax)")
    parser.add_argument("--fixed-root", type=Path, help="Pin the connector to one initialized archive")
    args = parser.parse_args()
    if args.fixed_root and args.project:
        parser.error("Choose either --fixed-root PATH or a positional archive path")
    project = args.fixed_root or args.project
    if project and args.action != "install":
        parser.error("Only install accepts an archive path")
    if sys.version_info < (3, 11):
        parser.error("Use Python 3.11 or newer")
    # Redirected Windows output can default to a code page without CJK characters.
    sys.stdout.reconfigure(encoding="utf-8")
    # ensurepip and its nested pip subprocess also print temporary paths on Windows.
    os.environ["PYTHONIOENCODING"] = "utf-8"
    env = HERE / ".runtime"
    python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    marker = env / ".ledger-desktop"
    if (HERE / "local-mcp.json").is_symlink():
        parser.error("Refusing linked configuration")
    if env.is_symlink() or (env.exists() and not marker.is_file()):
        parser.error("Unrecognized runtime directory")
    if args.action == "install":
        if project and not (project / ".research-lab/profile.json").is_file():
            parser.error("Pass an initialized Research Ledger directory")
        if not env.exists():
            venv.create(env, with_pip=True)
            marker.touch()
        wheel, = HERE.glob("research_ledger-*.whl")
        subprocess.run([python, "-I", "-X", "utf8", "-m", "pip", "--isolated", "install", "--no-index",
                        "--no-deps", "--force-reinstall", str(wheel)], check=True)
        client = (HERE / "client.txt").read_text().strip()
        result = subprocess.check_output([
            python, "-I", "-X", "utf8", "-c",
            "import sys; from research_ledger.adapters import generate_client_config as gen; "
            "print(gen(sys.argv[1], project_root=sys.argv[2], multi_project=not sys.argv[2], mode='full', with_review=True)['content'])",
            client, str(project.resolve()) if project else ""], encoding="utf8")
        entry = json.loads(result)["mcpServers"]["research-ledger"]
        entry["command"] = str(python)
        entry["args"][:0] = ["-I", "-m", "research_ledger.mcp_server"]
        config = {"mcpServers": {"research-ledger": entry}}
        (HERE / "local-mcp.json").write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf8")
        print("Fixed archive" if project else "Multi-project: no archive required at install time.")
        print("Import local-mcp.json and the skill ZIPs into your client. Bundled CLI:", python.parent / ("lab.exe" if sys.platform == "win32" else "lab"))
    elif not marker.exists():
        parser.error("Install first")
    if args.action == "uninstall":
        subprocess.run([python, "-I", "-X", "utf8", "-m", "pip", "--isolated", "uninstall", "-y", "research-ledger"], check=True)
        print("Runtime package removed. Remove the connector and skills in the client.")
        return
    # Use the installed module and a fresh process. Never execute commands read from JSON.
    subprocess.run([python, "-I", "-m", "research_ledger.desktop_check",
                    str(HERE / "local-mcp.json")], check=True)


if __name__ == "__main__":
    main()
