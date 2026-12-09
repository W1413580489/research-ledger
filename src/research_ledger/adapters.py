"""Verified multi-client configuration generators (Antigravity, Codex, Trae, WorkBuddy, DeepSeek Harness, Claude/Cursor)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SUPPORTED_CLIENTS = (
    "antigravity",
    "codex",
    "trae",
    "workbuddy",
    "deepseek-harness",
    "claude-code",
    "cursor",
    "generic",
)

_DATA_TEMPLATES = Path(__file__).resolve().parent / "data" / "templates"


def generate_client_config(
    client: str,
    *,
    project_root: str = ".",
    transport: str = "stdio",
    remote_url: str = "http://127.0.0.1:8765/mcp",
    server_name: str = "research-ledger",
) -> dict[str, Any]:
    """Generate official-spec-compliant configuration snippet & target path for the given client."""
    if client not in SUPPORTED_CLIENTS:
        raise ValueError(f"Unsupported client {client!r}; supported: {', '.join(SUPPORTED_CLIENTS)}")
    if transport not in ("stdio", "http"):
        raise ValueError("transport must be 'stdio' or 'http'")

    root_arg = str(project_root)

    if client == "antigravity":
        mcp_cfg = (
            {
                "mcpServers": {
                    server_name: {
                        "command": "research-ledger-mcp",
                        "args": ["--root", root_arg, "--transport", "stdio"],
                    }
                }
            }
            if transport == "stdio"
            else {
                "mcpServers": {
                    server_name: {
                        "serverUrl": remote_url,
                        "headers": {"Authorization": "Bearer ${RESEARCH_LEDGER_TOKEN}"},
                    }
                }
            }
        )
        return {
            "client": client,
            "target_path": "~/.gemini/config/plugins/research-ledger/mcp_config.json",
            "format": "json",
            "content": json.dumps(mcp_cfg, ensure_ascii=False, indent=2) + "\n",
            "notes": (
                "Copy `plugins/antigravity/research-ledger/` to `~/.gemini/config/plugins/research-ledger/` "
                "for full Plugin + Skill + MCP Apps side-pane review UI support."
            ),
        }

    if client == "codex":
        if transport == "stdio":
            toml = (
                f"[mcp_servers.{server_name}]\n"
                'command = "research-ledger-mcp"\n'
                f'args = ["--root", "{root_arg}", "--transport", "stdio"]\n'
                'disabled_tools = ["approve_proposal", "defer_proposal", "dismiss_proposal"]\n'
            )
        else:
            toml = (
                f"[mcp_servers.{server_name}]\n"
                f'url = "{remote_url}"\n'
                'bearer_token_env_var = "RESEARCH_LEDGER_TOKEN"\n'
                'disabled_tools = ["approve_proposal", "defer_proposal", "dismiss_proposal"]\n'
            )
        return {
            "client": client,
            "target_path": "~/.codex/config.toml (or .codex/config.toml)",
            "format": "toml",
            "content": toml,
            "notes": (
                "Codex CLI natively reads `AGENTS.md` in project root. Approvals remain enforced "
                "server-side (403 for agent role); use `lab review` in terminal for human approval."
            ),
        }

    if client == "trae":
        cfg = (
            {
                "mcpServers": {
                    server_name: {
                        "command": "research-ledger-mcp",
                        "args": ["--root", root_arg, "--transport", "stdio"],
                    }
                }
            }
            if transport == "stdio"
            else {
                "mcpServers": {
                    server_name: {
                        "url": remote_url,
                        "headers": {"Authorization": "Bearer ${RESEARCH_LEDGER_TOKEN}"},
                    }
                }
            }
        )
        return {
            "client": client,
            "target_path": "~/.trae/mcp.json (or <project>/.trae/mcp.json)",
            "format": "json",
            "content": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
            "notes": "Enable 'Project MCP' in TRAE Settings > MCP if using project-level `.trae/mcp.json`.",
        }

    if client == "workbuddy":
        cfg = (
            {
                "mcpServers": {
                    server_name: {
                        "command": "research-ledger-mcp",
                        "args": ["--root", root_arg, "--transport", "stdio"],
                    }
                }
            }
            if transport == "stdio"
            else {
                "mcpServers": {
                    server_name: {
                        "type": "http",
                        "url": remote_url,
                    }
                }
            }
        )
        return {
            "client": client,
            "target_path": "~/.workbuddy/mcp.json (or <workspace>/.workbuddy/mcp.json)",
            "format": "json",
            "content": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
            "notes": "Supports both local `stdio` and remote Streamable HTTP (`type: http`).",
        }

    if client == "deepseek-harness":
        if transport == "stdio":
            yml = (
                "- insert:\n"
                f"  - id: {server_name}-mcp\n"
                "    name: '@deepseek-ai/dsh-mcp-client'\n"
                "    config:\n"
                f'      serverName: "{server_name}"\n'
                '      transport: "stdio"\n'
                '      command: "research-ledger-mcp"\n'
                f'      args: ["--root", "{root_arg}", "--transport", "stdio"]\n'
            )
        else:
            yml = (
                "- insert:\n"
                f"  - id: {server_name}-mcp\n"
                "    name: '@deepseek-ai/dsh-mcp-client'\n"
                "    config:\n"
                f'      serverName: "{server_name}"\n'
                '      transport: "streamable-http"\n'
                f'      url: "{remote_url}"\n'
                "      headers:\n"
                '        Authorization: "Bearer ${credential:RESEARCH_LEDGER_TOKEN}"\n'
            )
        return {
            "client": client,
            "target_path": "$DSH_HOME/profiles/<profile>/cordis.patch.yml",
            "format": "yaml",
            "content": yml,
            "notes": (
                "First ensure `@deepseek-ai/dsh-mcp-client` is installed via "
                "`dsh plugin --profile <name> add @deepseek-ai/dsh-mcp-client`."
            ),
        }

    # claude-code / cursor / generic
    target_map = {
        "claude-code": ".mcp.json",
        "cursor": ".cursor/mcp.json (or ~/.cursor/mcp.json)",
        "generic": "mcp.json",
    }
    cfg = (
        {
            "mcpServers": {
                server_name: {
                    "command": "research-ledger-mcp",
                    "args": ["--root", root_arg, "--transport", "stdio"],
                }
            }
        }
        if transport == "stdio"
        else {
            "mcpServers": {
                server_name: {
                    "type": "http",
                    "url": remote_url,
                    "headers": {"Authorization": "Bearer ${RESEARCH_LEDGER_TOKEN}"},
                }
            }
        }
    )
    return {
        "client": client,
        "target_path": target_map[client],
        "format": "json",
        "content": json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
        "notes": "Standard MCP JSON configuration (stdio or Streamable HTTP 2025-03-26).",
    }


def build_antigravity_plugin_bundle(
    output_dir: Path,
    *,
    project_root: str = ".",
) -> Path:
    """Write a spec-compliant Antigravity plugin bundle (only valid plugin.json top-level fields)."""
    out = Path(output_dir).resolve()
    (out / "skills" / "research-ledger").mkdir(parents=True, exist_ok=True)
    (out / "rules").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "research-ledger",
        "displayName": "Research Ledger",
        "version": "0.2.1",
        "description": (
            "Multi-agent research & project ledger with single-transaction SQLite authority, "
            "role-isolated MCP read-only evidence, and non-intrusive proposal review."
        ),
        "suggestedPrompts": [
            "Read 08 current progress and summarize active citable claims and open conflicts",
            "Open the Proposal Review panel to inspect pending decision cards",
            "Reconcile new experiment manifests and export a scoped review package",
        ],
    }
    (out / "plugin.json").write_text(
        json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    mcp_cfg = generate_client_config("antigravity", project_root=project_root, transport="stdio")
    (out / "mcp_config.json").write_text(mcp_cfg["content"], encoding="utf-8")

    skill_src = _DATA_TEMPLATES / "SKILL.md"
    (out / "skills" / "research-ledger" / "SKILL.md").write_text(
        skill_src.read_text(encoding="utf-8"), encoding="utf-8"
    )

    (out / "rules" / "AGENTS.md").write_text(
        "# Research Ledger Workspace Guardrails\n\n"
        "- Always read `08` (or `06` in `personal-dev` profile) and `TIMELINE.md` before starting work.\n"
        "- Never hand-edit generated read-only views (`08`, `README.md`, `TIMELINE.md`, `07` top index).\n"
        "- Never delete or mutate historical entries in append-only documents (`00`, `01`, `03`, `05`, `06`, `07`).\n"
        "- Only cite claims whose status is `citable` or `citable_restricted` (with boundary note). "
        "Never cite `unapproved` or `citation_hold` claims.\n"
        "- Never write host-specific absolute paths into project documents or ledger metadata.\n",
        encoding="utf-8",
    )

    (out / "README.md").write_text(
        "# Research Ledger Plugin for Antigravity\n\n"
        "Copy this directory to `~/.gemini/config/plugins/research-ledger/` and update `--root` in "
        "`mcp_config.json` to your project directory (or point to a shared Streamable HTTP server).\n",
        encoding="utf-8",
    )
    return out
