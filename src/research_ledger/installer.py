"""Install client bundles without creating or selecting research archives."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

from .adapters import build_antigravity_plugin_bundle
from .codex_bundle import build
from .versions import VERSION, doctor

MARKET = "ledger-local"
PLUGIN = "research-ledger@ledger-local"
MARKER = ".research-ledger-installer"


def _codex(*args):
    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("Install Codex CLI with plugin support first.")
    proc = subprocess.run([cli, "plugin", *args], capture_output=True, encoding="utf8", timeout=90)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "Codex command failed")
    return proc.stdout


def _market(target):
    items = json.loads(_codex("marketplace", "list", "--json"))["marketplaces"]
    for item in items:
        if item["name"] == MARKET:
            if Path(item["root"]).resolve() != target.resolve():
                raise RuntimeError("ledger-local already points elsewhere. Review codex plugin marketplace list.")
            return True
    return False


def _prepare(stage, client, lang, uv, mode):
    codex = client == "codex"
    if codex:
        build(stage, mode=mode, lang=lang, executable=sys.executable)
        folder = stage / "plugins/research-ledger"
        config, manifest = folder / ".mcp.json", folder / ".codex-plugin/plugin.json"
    else:
        folder = build_antigravity_plugin_bundle(stage, mode=mode, with_review=mode == "full",
                                                 lang=lang, multi_project=True)
        config, manifest = folder / "mcp_config.json", folder / "plugin.json"
    doc = json.loads(config.read_text("utf8"))
    server = next(iter(doc["mcpServers"].values()))
    if uv:
        executable = shutil.which("uv")
        if not executable:
            raise RuntimeError("Install uv or omit --uv in a persistent Python environment.")
        server["command"] = executable
        prefix = ["tool", "run", "--from", f"research-ledger=={VERSION}", "research-ledger-mcp"]
    else:
        server["command"] = sys.executable
        prefix = ["-m", "research_ledger.mcp_server"]
    server["args"] = prefix + server["args"]
    config.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", "utf8")
    report = doctor([config], folder / "skills", [manifest])
    if report["issues"]:
        raise RuntimeError("lab doctor: " + ", ".join(report["issues"]))
    (stage / MARKER).write_text(client, "utf8")


def _sync_in_place(src: Path, dst: Path) -> None:
    """Replace directory contents in place when the running client locks target against rename."""
    src_files = {p.relative_to(src) for p in src.rglob("*") if p.is_file()}
    for rel in sorted(src_files):
        dest = dst / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, dest)
    for existing in sorted(dst.rglob("*"), reverse=True):
        rel = existing.relative_to(dst)
        if existing.is_file() and rel not in src_files:
            existing.unlink()
        elif existing.is_dir() and not any(existing.iterdir()):
            try:
                existing.rmdir()
            except OSError:
                pass


def manage(action, client, lang="en", uv=False, *, mode=None):
    codex = client == "codex"
    home = Path.home()
    base = home / ".research-ledger/clients" if codex else home / ".gemini/config/plugins"
    target = base / ("codex" if codex else "research-ledger")
    remove = action == "uninstall"
    if target.is_symlink() or getattr(target, "is_junction", lambda: False)():
        raise RuntimeError("Refusing a linked destination.")
    exists = target.exists()
    if exists and (not (target / MARKER).is_file() or (target / MARKER).read_text("utf8") != client):
        raise RuntimeError(f"Unmanaged installation at {target}. Back it up and move it first.")
    if remove and not exists:
        return {"status": "absent"}
    if not remove and mode is None:
        mode = "core"
        if exists:
            config = target / ("plugins/research-ledger/.mcp.json" if codex else "mcp_config.json")
            try:
                server, = json.loads(config.read_text("utf8"))["mcpServers"].values()
                args = server["args"]
                mode = args[args.index("--mode") + 1]
                if mode not in ("core", "full") or ("--with-review" in args) != (mode == "full"):
                    raise ValueError()
            except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
                raise ValueError("Cannot infer installed mode. Specify --mode core or full.") from exc
    registered = codex and _market(target)
    if registered and not exists:
        raise RuntimeError("Existing marketplace is not managed by this installer.")
    backup = home / ".research-ledger/backups" / (client + "-" + uuid.uuid4().hex)
    backup.mkdir(parents=True)
    if codex:
        cfg = Path(os.environ.get("CODEX_HOME") or home / ".codex") / "config.toml"
        if cfg.is_file():
            shutil.copy2(cfg, backup / "config.toml")
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage = Path(tmp) / "new"
        if not remove:
            _prepare(stage, client, lang, uv, mode)
        if remove and registered:
            installed = json.loads(_codex("list", "--marketplace", MARKET, "--json"))["installed"]
            if any(i["pluginId"] == PLUGIN for i in installed):
                _codex("remove", PLUGIN)
            _codex("marketplace", "remove", MARKET)
        in_place = False
        if exists:
            try:
                target.rename(backup / "bundle")
            except PermissionError:
                if remove:
                    raise
                shutil.copytree(target, backup / "bundle")
                in_place = True
        added = False
        try:
            if not remove:
                if in_place:
                    _sync_in_place(stage, target)
                else:
                    stage.rename(target)
                if codex:
                    if not registered:
                        _codex("marketplace", "add", str(target))
                        added = True
                    _codex("add", PLUGIN)
        except Exception:
            if in_place:
                _sync_in_place(backup / "bundle", target)
            else:
                if target.exists():
                    target.rename(backup / "failed")
                if exists:
                    (backup / "bundle").rename(target)
            if added:
                _codex("marketplace", "remove", MARKET)
            raise
    return {"status": "removed" if remove else "installed", "client": client,
            "path": str(target), "backup": str(backup), "restart_client": True}
