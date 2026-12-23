"""Multi-client configuration generators (Antigravity, Codex, Trae, WorkBuddy, DeepSeek Harness, Claude/Cursor)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .versions import PLUGIN_VERSION

SUPPORTED_CLIENTS = (
    "antigravity",
    "codex",
    "trae",
    "traework",
    "workbuddy",
    "codebuddy",
    "deepseek-harness",
    "claude-code",
    "cursor",
    "generic",
)

_DATA_TEMPLATES = Path(__file__).resolve().parent / "data" / "templates"


def bundle_skill(out: Path, name: str) -> None:
    """Use the same installed templates for Codex and Antigravity."""
    target = out / "skills" / name
    target.mkdir(parents=True, exist_ok=True)
    template = "SKILL.md" if name == "research-ledger" else f"{name}.md"
    (target / "SKILL.md").write_bytes((_DATA_TEMPLATES / template).read_bytes())
    if name == "research-ledger":
        refs = target / "references"
        refs.mkdir(exist_ok=True)
        for filename in ("workflow.md", "tools.md", "examples.md", "relationships.md", "troubleshooting.md"):
            (refs / filename).write_bytes((_DATA_TEMPLATES / "references" / filename).read_bytes())


def generate_client_config(
    client: str,
    *,
    project_root: str = ".",
    transport: str = "stdio",
    remote_url: str = "http://127.0.0.1:8765/mcp",
    server_name: str | None = None,
    mode: str = "core",
    with_review: bool = False,
    lang: str = "zh",
    multi_project: bool = False,
) -> dict[str, Any]:
    """Generate a client configuration template and setup instructions."""
    if client not in SUPPORTED_CLIENTS:
        raise ValueError(f"Unsupported client {client!r}; supported: {', '.join(SUPPORTED_CLIENTS)}")
    if transport not in ("stdio", "http"):
        raise ValueError("transport must be 'stdio' or 'http'")
    if mode not in ("core", "full", "notes-only", "review-only"):
        raise ValueError("mode must be 'core', 'full', 'notes-only', or 'review-only'")
    if mode == "notes-only" and with_review:
        raise ValueError("Use full --with-review or configure a separate review-only server.")
    server_name = server_name or {
        "notes-only": "research-ledger-field-notes", "review-only": "research-ledger-review",
    }.get(mode, "research-ledger")
    if not all(c.isascii() and (c.isalnum() or c in "-_") for c in server_name):
        raise ValueError("Use letters, digits, hyphens or underscores in the server name.")
    clean_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"

    root_arg = str(project_root)
    if multi_project:
        stdio_args = ["--multi-project", "--transport", "stdio", "--mode", mode, "--lang", clean_lang]
    else:
        stdio_args = ["--root", root_arg, "--transport", "stdio", "--mode", mode, "--lang", clean_lang]
    if with_review and mode in ("core", "full"):
        stdio_args.append("--with-review")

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
                        "variables": [{"name": "RESEARCH_LEDGER_TOKEN", "title": "Research Ledger token",
                                       "description": "Agent bearer token for this server"}],
                        "headers": {"Authorization": "Bearer ${RESEARCH_LEDGER_TOKEN}"},
                    }
                }
            }
        )
        return {
            "client": client,
            "target_path": f"~/.gemini/config/plugins/{server_name}/mcp_config.json",
            "format": "json",
            "content": json.dumps(mcp_cfg, ensure_ascii=False, indent=2) + "\n",
            "notes": "Install the matching plugin bundle. Configure the token in Antigravity for HTTP.",
        }

    if client == "codex":
        disabled_line = (
            ""
            if mode in ("notes-only", "review-only")
            else 'disabled_tools = ["approve_proposal", "defer_proposal", "dismiss_proposal"]\n'
        )
        if transport == "stdio":
            args_toml = json.dumps(stdio_args, ensure_ascii=False)
            toml = (
                f"[mcp_servers.{server_name}]\n"
                'command = "research-ledger-mcp"\n'
                f"args = {args_toml}\n"
                f"{disabled_line}"
            )
        else:
            toml = (
                f"[mcp_servers.{server_name}]\n"
                f'url = {json.dumps(remote_url, ensure_ascii=False)}\n'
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

    if client in ("trae", "traework", "workbuddy"):
        entry = (
            {"command": "research-ledger-mcp", "args": stdio_args}
            if transport == "stdio"
            else {"url": remote_url, "headers": {"Authorization": "Bearer <AGENT_TOKEN>"}}
        )
        if client == "workbuddy" and transport == "http":
            entry["type"] = "http"
        target = ("TRAE Settings > MCP (or <project>/.trae/mcp.json)" if client == "trae"
                  else "TraeWork Desktop > Settings > MCP > Local > Create > Manual configuration"
                  if client == "traework" else "WorkBuddy > Connectors > Custom connector")
        return {
            "client": client,
            "target_path": target,
            "format": "json",
            "content": json.dumps({"mcpServers": {server_name: entry}}, ensure_ascii=False, indent=2) + "\n",
            "notes": ("Set <AGENT_TOKEN> in private client settings only. Never commit credentials."
                      if transport == "http" else "For desktop browser panels see docs/CLIENT_SETUP.md."),
        }

    if client == "deepseek-harness":
        if transport == "stdio":
            args_yaml = json.dumps(stdio_args, ensure_ascii=False)
            yml = (
                "- insert:\n"
                f"  - id: {server_name}-mcp\n"
                "    name: '@deepseek-ai/dsh-mcp-client'\n"
                "    config:\n"
                f'      serverName: "{server_name}"\n'
                '      transport: "stdio"\n'
                '      command: "research-ledger-mcp"\n'
                f"      args: {args_yaml}\n"
            )
        else:
            yml = (
                "- insert:\n"
                f"  - id: {server_name}-mcp\n"
                "    name: '@deepseek-ai/dsh-mcp-client'\n"
                "    config:\n"
                f'      serverName: "{server_name}"\n'
                '      transport: "streamable-http"\n'
                f'      url: {json.dumps(remote_url, ensure_ascii=False)}\n'
                "      expandTemplates: true\n"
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

    # CodeBuddy Code, Claude Code, Cursor and generic MCP JSON
    target_map = {
        "codebuddy": "~/.codebuddy/.mcp.json (or .mcp.json)",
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
    entry = cfg["mcpServers"][server_name]
    if transport == "stdio" and client in ("codebuddy", "claude-code"):
        entry["type"] = "stdio"
    if client == "cursor" and transport == "http":
        entry["headers"]["Authorization"] = "Bearer ${env:RESEARCH_LEDGER_TOKEN}"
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
    with_review: bool = False,
    lang: str = "zh",
    transport: str = "stdio",
    remote_url: str = "http://127.0.0.1:8765/mcp",
    multi_project: bool = False,
) -> Path:
    """Write a spec-compliant Antigravity plugin bundle (only valid plugin.json top-level fields)."""
    out = Path(output_dir).resolve()
    (out / "skills" / "research-ledger").mkdir(parents=True, exist_ok=True)
    (out / "rules").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "research-ledger",
        "displayName": "Research Ledger",
        "version": PLUGIN_VERSION,
        "description": (
            "Multi-agent research & project ledger with multi-project archive identity isolation, "
            "single-transaction SQLite authority, role-isolated MCP read-only evidence, and non-intrusive proposal review."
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
        transport=transport,
        remote_url=remote_url,
        mode=mode,
        with_review=with_review,
        lang=lang,
        multi_project=multi_project,
    )
    (out / "mcp_config.json").write_text(mcp_cfg["content"], encoding="utf-8")

    bundle_skill(out, "research-ledger")
    if mode == "full":
        bundle_skill(out, "field-notes")
    if with_review:
        bundle_skill(out, "research-review")

    (out / "rules" / "AGENTS.md").write_text(
        "# Research Ledger Workspace Guardrails\n\n"
        "- **Resume or Verify Research Archive Identity First**: At the start of a new conversation in a project workspace, call `binding_resume(workspace_path=\"<current workspace>\")` to automatically resume the user-approved archive anchored by `.research-ledger.json`, same-directory `.research-lab`, or local workspace binding. Only for explicit new-archive requests with no_approved_anchor, collect missing name, profile and empty folder via host questions or concise text, or offer the Research Archive Identity Card. After explicit workspace consent use lab bind create and resume from the original workspace. Never guess, initialize over existing files, switch projects silently or persist a session-only choice.\n"
        "- In personal-dev, save_discussion is for plans and consensus only. Log every test, regression and real-device run via record_batch or reconcile, then record_claim for observed results. Include validation_scope and validation_note in summary when known.\n"
        "- Call list_timeline_groups with plan_id before tagging a new run in summary.timeline_group. Reuse task_id and group_id in the same dataset and protocol. For new entries supply titles and let the server assign IDs. Keep each run separate. Omit tags on same-manifest status changes, unknown membership or unsupported servers. Never confirm merges for the user.\n"
        "- Always read `08` (or `06` in `personal-dev` profile) and `TIMELINE.md` before starting work.\n"
        "- Never hand-edit generated read-only views (`08`, `README.md`, `TIMELINE.md`, `07` top index).\n"
        "- Never delete or mutate historical entries in append-only documents (`00`, `01`, `03`, `05`, `06`, `07`).\n"
        "- Only cite claims whose status is `citable` or `citable_restricted` (with boundary note). "
        "Never cite `unapproved` or `citation_hold` claims.\n"
        "- **Offer Side-Pane Views Non-Intrusively**: After submitting a gated proposal (`propose_gated_change`), briefly ask whether to open Proposal Review (`list_pending_proposals`); when the user asks about progress, roadmap, or experiment comparisons, answer concisely from `08`/`get_current_status` and offer to open Research Review (`review_open`). Only open panels when the user agrees or explicitly asks.\n"
        "- Never write host-specific absolute paths into project documents or ledger metadata.\n",
        encoding="utf-8",
    )

    readme_body = (
        "# Research Ledger Plugin for Antigravity\n\n"
        "Place this directory under `~/.gemini/config/plugins/research-ledger/` "
        "(Antigravity discovers it automatically — never hand-edit `~/.gemini/config/config.json`).\n\n"
        + (
            "Configured in `--multi-project` mode: on first open of any panel, fill in the "
            "**Research Archive Identity Card (`研究档案身份证`)** (folder + project name) before generating `00~08`.\n"
            if multi_project
            else "Update `--root` in `mcp_config.json` to your project directory (or switch to `--multi-project`).\n"
        )
    )
    (out / "README.md").write_text(readme_body, encoding="utf-8")
    return out


def build_antigravity_field_notes_plugin_bundle(
    output_dir: Path,
    *,
    project_root: str = ".",
    lang: str = "zh",
    transport: str = "stdio",
    remote_url: str = "http://127.0.0.1:8765/mcp",
    multi_project: bool = False,
) -> Path:
    """Write the optional standalone Field Notes Antigravity plugin bundle (on-demand extension)."""
    out = Path(output_dir).resolve()
    (out / "skills" / "field-notes").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "research-ledger-field-notes",
        "displayName": "Field Notes (Optional Extension)",
        "version": PLUGIN_VERSION,
        "description": (
            "Optional zero-pollution Field Notes extension for Research Ledger with multi-project archive identity isolation: "
            "capture verbatim multi-AI excerpts into customizable physical buckets with automatic context snapshots."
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
        transport=transport,
        remote_url=remote_url,
        server_name="research-ledger-field-notes",
        mode="notes-only",
        lang=lang,
        multi_project=multi_project,
    )
    (out / "mcp_config.json").write_text(mcp_cfg["content"], encoding="utf-8")

    bundle_skill(out, "field-notes")

    (out / "README.md").write_text(
        "# Field Notes Optional Extension for Antigravity\n\n"
        "Install this plugin **only if you want the optional Field Notes sidecar**.\n\n"
        "Copy this directory to `~/.gemini/config/plugins/research-ledger-field-notes/` and adjust `--root` "
        "and `--lang` (`zh` or `en`) in `mcp_config.json`.\n",
        encoding="utf-8",
    )
    return out


def build_antigravity_review_plugin_bundle(
    output_dir: Path,
    *,
    project_root: str = ".",
    lang: str = "zh",
    transport: str = "stdio",
    remote_url: str = "http://127.0.0.1:8765/mcp",
    multi_project: bool = False,
) -> Path:
    """Write the optional standalone read-only Research Review Antigravity plugin bundle."""
    out = Path(output_dir).resolve()
    (out / "skills" / "research-review").mkdir(parents=True, exist_ok=True)

    plugin_json = {
        "name": "research-ledger-review",
        "displayName": "Research Review (Optional Read-Only Extension)",
        "version": PLUGIN_VERSION,
        "description": (
            "Optional read-only Research Review extension for Research Ledger: inspect roadmap evolution, "
            "compare experiments across 03-06 without synthetic ranking, and replay decisions by ledger_seq."
        ),
        "suggestedPrompts": [
            "Open the Research Review panel to trace the research roadmap and unlinked branches",
            "Compare recent experiment batches side by side and highlight differing conditions",
            "Replay the research decision timeline before the latest claim downgrade",
        ],
    }
    (out / "plugin.json").write_text(
        json.dumps(plugin_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    mcp_cfg = generate_client_config(
        "antigravity",
        project_root=project_root,
        transport=transport,
        remote_url=remote_url,
        server_name="research-ledger-review",
        mode="review-only",
        lang=lang,
        multi_project=multi_project,
    )
    (out / "mcp_config.json").write_text(mcp_cfg["content"], encoding="utf-8")

    bundle_skill(out, "research-review")

    (out / "README.md").write_text(
        "# Research Review Optional Extension for Antigravity (Read-Only)\n\n"
        "Install this plugin independently on top of Research Ledger Core — it does **not** require Field Notes "
        "and never reads `notes/` or writes to the ledger.\n\n"
        "Copy this directory to `~/.gemini/config/plugins/research-ledger-review/` and adjust `--root` "
        "and `--lang` (`zh` or `en`) in `mcp_config.json`, or run `lab --root <dir> review-ui --open` "
        "for a large local browser window.\n",
        encoding="utf-8",
    )
    return out
