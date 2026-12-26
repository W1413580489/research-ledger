"""Build self-upload client plugin bundles for TraeWork and WorkBuddy / CodeBuddy.

Produces zero-dependency, host-safe directories and ZIP archives without ever
mutating private client databases or settings files.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from typing import Any

from .adapters import PLUGIN_VERSION, bundle_skill
from .versions import VERSION

BUNDLE_CLIENTS = ("traework", "workbuddy", "codebuddy")

_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none">
  <rect width="64" height="64" rx="14" fill="#1E3A5F"/>
  <rect x="16" y="13" width="32" height="38" rx="4" fill="#F8FAFC"/>
  <path d="M23 23h18M23 31h18M23 39h11" stroke="#1E3A5F" stroke-width="3.2" stroke-linecap="round"/>
  <circle cx="43" cy="41" r="6" fill="#10B981"/>
  <path d="M40.3 41l1.8 1.9 3.6-3.7" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
"""

_PLUGIN_RULES_AGENTS_MD = """# Research Ledger Workspace Guardrails

- At the start of a new conversation in a project workspace, call `binding_resume(workspace_path="<current workspace>")` to resume a user-approved archive. Never guess, initialize over existing files, or switch projects silently.
- Always read `08` (or `06` in `personal-dev`) and `TIMELINE.md` before starting work.
- Never hand-edit generated read-only views (`08`, `README.md`, `TIMELINE.md`, `07` top index) and never mutate historical entries in append-only documents (`00`, `01`, `03`, `05`, `06`, `07`).
- Only cite claims whose status is `citable` or `citable_restricted` (with boundary note). Never cite `unapproved` or `citation_hold` claims.
- Autonomous agent sessions never self-approve proposals; human approval happens via `lab review --gui`, `lab review`, dedicated `human_approver` HTTP channel, or Git PR.
- Never write host-specific absolute paths into project documents or ledger metadata.
"""


def _zip_directory(src_dir: Path, dst_zip: Path) -> None:
    dst_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(src_dir.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(src_dir).as_posix())


def _build_skill_zips(skills_parent: Path, out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    for skill in ("research-ledger", "field-notes", "research-review"):
        skill_dir = skills_parent / "skills" / skill
        zip_path = out_dir / f"{skill}.zip"
        _zip_directory(skill_dir, zip_path)
        created.append(str(zip_path))
    return created


def build_client_bundle(
    client: str,
    output: Path,
    *,
    lang: str = "zh",
    uv: bool = False,
    root: Path | None = None,
    fixed_root: bool = False,
    executable: str | None = None,
    bindings_dir: Path | None = None,
) -> dict[str, Any]:
    """Build a self-upload bundle (native plugin dir + plugin ZIP + standalone MCP JSON + skill ZIPs)."""
    client_key = client.strip().lower()
    if client_key not in BUNDLE_CLIENTS:
        raise ValueError(f"Unsupported bundle client {client!r}; choose from {BUNDLE_CLIENTS}")
    if fixed_root and root is None:
        raise ValueError("--fixed-root requires --root")

    resolved_root: Path | None = None
    if root is not None:
        resolved_root = Path(root).resolve(strict=True)
        if not (resolved_root / ".research-lab").is_dir():
            raise ValueError("Choose an initialized research ledger directory (missing .research-lab)")

    if resolved_root is not None and not fixed_root:
        from .bindings import UserBindingStore

        UserBindingStore(config_dir=bindings_dir).register_ledger(resolved_root)

    if fixed_root and resolved_root is not None:
        mcp_args = [
            "--root",
            str(resolved_root),
            "--transport",
            "stdio",
            "--lang",
            lang,
            "--mode",
            "full",
            "--with-review",
        ]
    else:
        mcp_args = [
            "--multi-project",
            "--transport",
            "stdio",
            "--lang",
            lang,
            "--mode",
            "full",
            "--with-review",
        ]
        if bindings_dir is not None:
            mcp_args.extend(["--bindings-dir", str(Path(bindings_dir).resolve())])

    if uv:
        command = "uvx"
        full_args = ["--from", f"research-ledger=={VERSION}", "research-ledger-mcp", *mcp_args]
    else:
        command = str(Path(executable or sys.executable).resolve())
        full_args = ["-m", "research_ledger.mcp_server", *mcp_args]

    mcp_config = {
        "mcpServers": {
            "research-ledger": {
                "command": command,
                "args": full_args,
            }
        }
    }

    out = Path(output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    en = lang == "en"

    # Standalone MCP config ready for manual paste/import
    standalone_mcp = out / "mcp-config.json"
    standalone_mcp.write_text(json.dumps(mcp_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if client_key == "traework":
        plugin_dir = out / "plugin"
        (plugin_dir / ".trae-plugin").mkdir(parents=True, exist_ok=True)
        (plugin_dir / "assets").mkdir(parents=True, exist_ok=True)

        trae_manifest = {
            "name": "research-ledger",
            "version": PLUGIN_VERSION,
            "description": (
                "Plan experiments, trace claims to immutable evidence, keep verbatim field notes, and run read-only research reviews."
                if en
                else "面向计算机科研的实验管理与证据追踪账本，支持多项目绑定、科研现场笔记、待审决策与只读研究复盘。"
            ),
            "author": {"name": "Research Ledger"},
            "license": "MIT",
            "keywords": ["research", "experiment-tracking", "evidence", "mcp-app"],
            "i18n": {
                "display_name": {
                    "en": "Research Ledger",
                    "zh-cn": "研究账本 (Research Ledger)",
                },
                "description": {
                    "en": "Plan experiments, trace claims to immutable evidence, keep verbatim field notes, and run read-only research reviews.",
                    "zh-cn": "面向计算机科研的实验管理与证据追踪账本，支持多项目绑定、科研现场笔记、待审决策与只读研究复盘。",
                },
            },
            "interface": {
                "displayName": "Research Ledger" if en else "研究账本",
                "shortDescription": (
                    "Experiment tracking, evidence lineage & review"
                    if en
                    else "实验管理、证据追踪、现场笔记与只读复盘"
                ),
                "longDescription": (
                    "Track experiment plans, batches, immutable evidence, citable claims, verbatim field notes, and read-only roadmap/timeline/experiment reviews."
                    if en
                    else "在本地记录实验方案、运行批次、不可变证据与可引用结论，附带零 AI 摘要污染的现场笔记和只读研究复盘。"
                ),
                "developerName": "Research Ledger",
                "category": "Productivity",
                "capabilities": ["Read", "Write", "Interactive"],
                "brandColor": "#1E3A5F",
                "logo": "./assets/icon.svg",
                "composerIcon": "./assets/icon.svg",
            },
            "skills": "./skills/",
            "mcp": "./.mcp.json",
        }
        (plugin_dir / ".trae-plugin" / "plugin.json").write_text(
            json.dumps(trae_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (plugin_dir / ".mcp.json").write_text(
            json.dumps(mcp_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (plugin_dir / "assets" / "icon.svg").write_text(_ICON_SVG, encoding="utf-8")

        for skill in ("research-ledger", "field-notes", "research-review"):
            bundle_skill(plugin_dir, skill)

        plugin_zip = out / f"research-ledger-traework-{VERSION}.zip"
        _zip_directory(plugin_dir, plugin_zip)
        skill_zips = _build_skill_zips(plugin_dir, out / "skills-zip")

        readme_text = (
            "# Research Ledger · TraeWork Self-Upload Bundle\n\n"
            "1. **MCP Server**: Open TraeWork `Settings -> MCP -> Local -> Create -> Manual configuration`, paste `mcp-config.json`.\n"
            "2. **Skills**: Upload the three ZIPs under `skills-zip/` (`research-ledger.zip`, `field-notes.zip`, `research-review.zip`) in TraeWork Skills.\n"
            "3. **Native Plugin Archive**: `plugin/` and `research-ledger-traework-*.zip` follow `.trae-plugin/plugin.json` + `.mcp.json` + `skills/` for local plugin import.\n"
            if en
            else "# Research Ledger · TraeWork 自上传适配包\n\n"
            "1. **导入 MCP 服务**：打开 TraeWork「设置 → MCP → 本地 → 创建 → 手动配置」，直接粘贴本目录中的 `mcp-config.json`。\n"
            "2. **导入 Skills**：在 TraeWork 技能管理中上传 `skills-zip/` 下的 3 个压缩包（`research-ledger.zip`、`field-notes.zip`、`research-review.zip`）。\n"
            "3. **原生插件目录与压缩包**：`plugin/` 与 `research-ledger-traework-*.zip` 已按 `.trae-plugin/plugin.json` + `.mcp.json` + `skills/` 规范打好，支持原生插件导入。\n"
        )
        (out / "README.md").write_text(readme_text, encoding="utf-8")
        return {
            "client": "traework",
            "version": VERSION,
            "output_dir": str(out),
            "plugin_dir": str(plugin_dir),
            "plugin_zip": str(plugin_zip),
            "mcp_config": str(standalone_mcp),
            "skill_zips": skill_zips,
            "multi_project": not fixed_root,
        }

    # WorkBuddy / CodeBuddy plugin + marketplace bundle
    plugin_dir = out / "plugins" / "research-ledger"
    (plugin_dir / ".codebuddy-plugin").mkdir(parents=True, exist_ok=True)
    (plugin_dir / "rules").mkdir(parents=True, exist_ok=True)

    cb_manifest = {
        "name": "research-ledger",
        "version": PLUGIN_VERSION,
        "description": (
            "Research experiment tracking, immutable evidence lineage, verbatim field notes, and read-only research review."
            if en
            else "面向计算机科研的实验管理与证据追踪账本，支持多项目绑定、科研现场笔记、待审决策与只读研究复盘。"
        ),
        "author": {"name": "Research Ledger"},
        "license": "MIT",
        "keywords": ["research", "experiment-tracking", "evidence", "mcp"],
    }
    (plugin_dir / ".codebuddy-plugin" / "plugin.json").write_text(
        json.dumps(cb_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (plugin_dir / ".mcp.json").write_text(
        json.dumps(mcp_config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (plugin_dir / "rules" / "AGENTS.md").write_text(_PLUGIN_RULES_AGENTS_MD, encoding="utf-8")

    for skill in ("research-ledger", "field-notes", "research-review"):
        bundle_skill(plugin_dir, skill)

    marketplace = {
        "name": "research-ledger-local",
        "description": (
            "Local plugin marketplace for Research Ledger"
            if en
            else "Research Ledger 本地自托管插件市场"
        ),
        "plugins": [
            {
                "name": "research-ledger",
                "version": PLUGIN_VERSION,
                "source": "./plugins/research-ledger",
                "description": cb_manifest["description"],
            }
        ],
    }
    marketplace_path = out / "marketplace.json"
    marketplace_path.write_text(json.dumps(marketplace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    plugin_zip = out / f"research-ledger-{client_key}-{VERSION}.zip"
    _zip_directory(plugin_dir, plugin_zip)
    skill_zips = _build_skill_zips(plugin_dir, out / "skills-zip")

    readme_text = (
        f"# Research Ledger · {client_key.capitalize()} Self-Upload Bundle\n\n"
        "1. **Plugin Marketplace (Recommended)**: Add this folder via `/plugin marketplace add <path>` (or `codebuddy plugin marketplace add <path>`) and install `research-ledger`.\n"
        "2. **Custom Connector / Manual MCP**: Import `mcp-config.json` in WorkBuddy Custom Connector or `~/.codebuddy/.mcp.json`.\n"
        "3. **Standalone Skills**: Upload the three ZIPs under `skills-zip/` (`research-ledger.zip`, `field-notes.zip`, `research-review.zip`).\n"
        if en
        else f"# Research Ledger · {client_key.capitalize()} 自上传适配包\n\n"
        "1. **插件市场一键接入（推荐）**：在客户端执行 `/plugin marketplace add <本目录路径>`（或 `codebuddy plugin marketplace add <本目录路径>`），再安装 `research-ledger`。\n"
        "2. **自定义连接器 / 手动 MCP**：在 WorkBuddy「连接器管理 → 自定义连接器」或 `~/.codebuddy/.mcp.json` 中导入 `mcp-config.json`。\n"
        "3. **独立技能包**：如仅需单独上传技能，可直接上传 `skills-zip/` 下的 3 个压缩包。\n"
    )
    (out / "README.md").write_text(readme_text, encoding="utf-8")
    return {
        "client": client_key,
        "version": VERSION,
        "output_dir": str(out),
        "marketplace_json": str(marketplace_path),
        "plugin_dir": str(plugin_dir),
        "plugin_zip": str(plugin_zip),
        "mcp_config": str(standalone_mcp),
        "skill_zips": skill_zips,
        "multi_project": not fixed_root,
    }
