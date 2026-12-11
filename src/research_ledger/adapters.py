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
    mode: str = "core",
    lang: str = "zh",
) -> dict[str, Any]:
    """Generate official-spec-compliant configuration snippet & target path for the given client."""
    if client not in SUPPORTED_CLIENTS:
        raise ValueError(f"Unsupported client {client!r}; supported: {', '.join(SUPPORTED_CLIENTS)}")
    if transport not in ("stdio", "http"):
        raise ValueError("transport must be 'stdio' or 'http'")
    if mode not in ("core", "full", "notes-only"):
        raise ValueError("mode must be 'core', 'full', or 'notes-only'")
    clean_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"

    root_arg = str(project_root)
    stdio_args = ["--root", root_arg, "--transport", "stdio", "--mode", mode, "--lang", clean_lang]

    if client == "antigravity":
        mcp_cfg = (
            {
                "mcpServers": {
                    server_name: {
                        "command": "research-ledger-mcp",
                        "args": stdio_args,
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
        disabled_line = (
            ""
            if mode == "notes-only"
            else 'disabled_tools = ["approve_proposal", "defer_proposal", "dismiss_proposal"]\n'
        )
        if transport == "stdio":
            args_toml = ", ".join(f'"{a}"' for a in stdio_args)
            toml = (
                f"[mcp_servers.{server_name}]\n"
                'command = "research-ledger-mcp"\n'
                f"args = [{args_toml}]\n"
                f"{disabled_line}"
            )
        else:
            toml = (
                f"[mcp_servers.{server_name}]\n"
                f'url = "{remote_url}"\n'
                'bearer_token_env_var = "RESEARCH_LEDGER_TOKEN"\n'
                f"{disabled_line}"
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
                        "args": stdio_args,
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
                        "args": stdio_args,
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
            args_yaml = ", ".join(f'"{a}"' for a in stdio_args)
            yml = (
                "- insert:\n"
                f"  - id: {server_name}-mcp\n"
                "    name: '@deepseek-ai/dsh-mcp-client'\n"
                "    config:\n"
                f'      serverName: "{server_name}"\n'
                '      transport: "stdio"\n'
                '      command: "research-ledger-mcp"\n'
                f"      args: [{args_yaml}]\n"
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
                    "args": stdio_args,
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
    mode: str = "core",
    lang: str = "zh",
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

    mcp_cfg = generate_client_config(
        "antigravity",
        project_root=project_root,
        transport="stdio",
        mode=mode,
        lang=lang,
    )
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
        "# Research Ledger Plugin for Antigravity (Core)\n\n"
        "Copy this directory to `~/.gemini/config/plugins/research-ledger/` and update `--root` in "
        "`mcp_config.json` to your project directory (or point to a shared Streamable HTTP server).\n\n"
        "To also install the optional **Field Notes** extension, copy "
        "`plugins/antigravity/research-ledger-field-notes/` or run `lab setup`.\n",
        encoding="utf-8",
    )
    return out


def build_antigravity_field_notes_plugin_bundle(
    output_dir: Path,
    *,
    project_root: str = ".",
    lang: str = "zh",
) -> Path:
    """Write the optional standalone Field Notes Antigravity plugin bundle (on-demand extension)."""
    out = Path(output_dir).resolve()
    (out / "skills" / "field-notes").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "research-ledger-field-notes",
        "displayName": "Field Notes (Optional Extension)",
        "version": "0.2.1",
        "description": (
            "Optional zero-pollution Field Notes extension for Research Ledger: capture verbatim "
            "multi-AI excerpts into customizable physical buckets with automatic context snapshots."
        ),
        "suggestedPrompts": [
            "Open the Field Notes panel to capture or browse verbatim excerpts",
            "Save the highlighted sentences above into Counter & Risk verbatim without summarizing",
            "Pull my recent Field Notes from Paper Material without AI speculation",
        ],
    }
    (out / "plugin.json").write_text(
        json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    mcp_cfg = generate_client_config(
        "antigravity",
        project_root=project_root,
        transport="stdio",
        server_name="research-ledger-field-notes",
        mode="notes-only",
        lang=lang,
    )
    (out / "mcp_config.json").write_text(mcp_cfg["content"], encoding="utf-8")

    (out / "skills" / "field-notes" / "SKILL.md").write_text(
        "---\n"
        "name: field-notes\n"
        "description: Optional Field Notes extension discipline — zero-pollution verbatim capture into customizable physical buckets.\n"
        "---\n\n"
        "# Field Notes Optional Extension Skill\n\n"
        "1. **Human-Initiated Only**: Call `note_capture` ONLY when the user explicitly asks to save a snippet. Never auto-capture in the background.\n"
        "2. **Verbatim & Zero AI Pollution**: Save only the exact sentences indicated by the user. Never pass `summary`, `analysis`, `interpretation`, or `tags`.\n"
        "3. **Verbatim Trigger Prompts**: If passing `user_prompts_verbatim`, copy the user's exact prompt verbatim without paraphrasing.\n"
        "4. **One-Line Confirmation**: After saving, reply with one brief confirmation line (e.g. `Saved to Counter & Risk (id: ...)`). Do not ask follow-up organizing questions.\n"
        "5. **Clean Retrieval**: Call `note_pull(..., include_ai_speculation=false)` by default so human intent, objective snapshot, and verbatim excerpt are shown cleanly.\n",
        encoding="utf-8",
    )

    (out / "README.md").write_text(
        "# Field Notes Optional Extension for Antigravity\n\n"
        "Install this plugin **only if you want the optional Field Notes sidecar**.\n\n"
        "Copy this directory to `~/.gemini/config/plugins/research-ledger-field-notes/` and adjust `--root` "
        "and `--lang` (`zh` or `en`) in `mcp_config.json`.\n",
        encoding="utf-8",
    )
    return out
