"""Build a local Codex marketplace plugin for Research Ledger.

Default behavior builds a multi-project isolated plugin (`--multi-project`):
no single ledger is hardcoded at install time, and every window/session must
explicitly bind a ledger folder before reading or writing (preventing cross-project
mix-writes). Passing `--root` optionally registers that ledger in the user's local
known-ledgers picker; pass `--fixed-root` together with `--root` only if you
explicitly want a single-ledger locked install.
"""
import json
import shutil
from pathlib import Path


def build(
    output: Path,
    *,
    root: Path | None = None,
    lang: str | None = None,
    fixed_root: bool = False,
    mode: str = "core",
    executable: str | None = None,
    bindings_dir: Path | None = None,
) -> None:
    if mode not in ("core", "full"):
        raise ValueError("Use core or full")
    if fixed_root and root is None:
        raise ValueError("--fixed-root requires --root")
    resolved_root: Path | None = None
    if root is not None:
        resolved_root = root.resolve(strict=True)
        if not (resolved_root / ".research-lab").is_dir():
            raise ValueError("Choose an initialized research ledger")
    command = executable or shutil.which("research-ledger-mcp")
    if not command:
        raise RuntimeError("Install research-ledger before building the plugin")
    if lang is None:
        if resolved_root is not None:
            from research_ledger.db import ResearchLedger

            lang = ResearchLedger(resolved_root).profile.lang
        else:
            lang = "zh"
    en = lang == "en"

    # In default multi-project mode, optionally seed the user's local picker with --root (never written into the ledger)
    if resolved_root is not None and not fixed_root:
        from research_ledger.bindings import UserBindingStore

        UserBindingStore(config_dir=bindings_dir).register_ledger(resolved_root)

    mcp_args: list[str]
    if fixed_root and resolved_root is not None:
        mcp_args = [
            "--root", str(resolved_root),
            "--transport", "stdio", "--lang", lang,
            "--mode", mode,
        ]
    else:
        mcp_args = [
            "--multi-project",
            "--transport", "stdio", "--lang", lang,
            "--mode", mode,
        ]
        if bindings_dir is not None:
            mcp_args.extend(["--bindings-dir", str(bindings_dir.resolve())])

    if mode == "full":
        mcp_args.append("--with-review")
    from research_ledger.adapters import PLUGIN_VERSION, bundle_skill

    name = "research-ledger"
    plugin = output / "plugins" / name
    files = {
        output / ".agents/plugins/marketplace.json": {
            "name": "ledger-local",
            "interface": {"displayName": "Research Ledger · Local" if en else "研究账本 · 本地"},
            "plugins": [{
                "name": name, "source": {"source": "local", "path": "./plugins/" + name},
                "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                "category": "Productivity",
            }],
        },
        plugin / ".codex-plugin/plugin.json": {
            "name": name, "version": PLUGIN_VERSION,
            "description": (
                "Local research & engineering ledger with archive identity card, workspace anchor auto-resume, field notes, proposal review, and read-only research review."
                if not fixed_root
                else "Local research & engineering ledger with field notes, proposal review, and read-only research review."
            ),
            "skills": "./skills/",
            "mcpServers": "./.mcp.json",
            "interface": {
                "displayName": "Research Ledger" if en else "研究账本",
                "shortDescription": "Archive identity, field notes, decisions & review" if en else "研究档案、现场笔记、决策审阅与复盘",
                "category": "Productivity", "capabilities": ["Read", "Write"],
                "defaultPrompt": ["Open Field Notes", "Show pending decisions", "Open Research Review"]
                                 if en else ["打开科研现场笔记", "查看待审决策", "打开研究复盘"],
            },
        },
        plugin / ".mcp.json": {
            "mcpServers": {"research-ledger-local": {
                "type": "stdio",
                "disabled_tools": ["approve_proposal", "defer_proposal", "dismiss_proposal"],
                "command": str(Path(command).resolve()),
                "args": mcp_args,
            }},
        },
    }
    skills = ["research-ledger"]
    if mode == "full":
        skills.extend(["field-notes", "research-review"])
    else:
        manifest = files[plugin / ".codex-plugin/plugin.json"]
        manifest["description"] = "Research Ledger core: project identity, runs, evidence and proposals."
        manifest["interface"].update(
            shortDescription="Progress and evidence" if en else "项目进度与证据",
            defaultPrompt=["Show current progress"] if en else ["查看当前进度"],
        )
        if any((plugin / "skills" / n).exists() for n in ("field-notes", "research-review")):
            raise ValueError("Use a fresh output directory for a core bundle")
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for skill in skills:
        bundle_skill(plugin, skill)
