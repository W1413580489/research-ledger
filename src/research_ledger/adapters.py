"""Multi-client configuration generators (Antigravity, Codex, Trae, WorkBuddy, DeepSeek Harness, Claude/Cursor)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SUPPORTED_CLIENTS = (
    "antigravity",
    "codex",
    "trae",
    "workbuddy",
    "codebuddy",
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

    if client in ("trae", "workbuddy"):
        entry = (
            {"command": "research-ledger-mcp", "args": stdio_args}
            if transport == "stdio"
            else {"url": remote_url, "headers": {"Authorization": "Bearer <AGENT_TOKEN>"}}
        )
        if client == "workbuddy" and transport == "http":
            entry["type"] = "http"
        target = ("TRAE Settings > MCP (or <project>/.trae/mcp.json)" if client == "trae"
                  else "WorkBuddy > Connectors > Custom connector")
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
        "version": "0.3.0",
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

    skill_src = _DATA_TEMPLATES / "SKILL.md"
    (out / "skills" / "research-ledger" / "SKILL.md").write_text(
        skill_src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    if mode == "full":
        (out / "skills" / "field-notes").mkdir(parents=True, exist_ok=True)
        (out / "skills" / "field-notes" / "SKILL.md").write_text(
            "---\n"
            "name: field-notes\n"
            "description: Optional Field Notes extension discipline — zero-pollution verbatim capture into customizable physical buckets.\n"
            "---\n\n"
            "# Field Notes Optional Extension Skill\n\n"
            "0. **Verify Research Archive Identity First**. Before capturing or reading notes, ensure the user has bound the target research archive via the Research Archive Identity Card (`研究档案身份证`) in the Field Notes panel (or `lab bind`). Never guess or self-bind across projects; if unbound (`LEDGER_UNBOUND`), stop and ask the user to select or create their archive in the panel.\n"
            "1. **Human-initiated capture**. Call `note_capture` only for an explicit save request. Copy only the selected excerpt. Never supply `summary`, `analysis`, `interpretation`, or `tags`. Omit the bucket unless the user chose one. Missing intent stays empty. Never use the question as intent.\n"
            "2. **Original question**. Optionally copy one directly available, permitted triggering question verbatim. Do not reconstruct it, fetch a conversation, or ask extra questions.\n"
            "3. **Confirmation**. Confirm a save in one line with the actual bucket and ID.\n"
            "4. **Open and read**. Use `note_open` to open the panel. Only call `note_pull` for requested records. Default to `include_ai_speculation=false` and show original material, source, recorded user words and context. Treat missing intent as unknown.\n"
            "5. **Analysis**. Only analyze on request. Label possible uses as current suggestions. Never infer past intent from a bucket, excerpt, or project goal. Never write suggestions back as original intent.\n",
            encoding="utf-8",
        )
    if with_review:
        (out / "skills" / "research-review").mkdir(parents=True, exist_ok=True)
        (out / "skills" / "research-review" / "SKILL.md").write_text(
            "---\n"
            "name: research-review\n"
            "description: Optional read-only Research Review extension — cross-file roadmap, experiment comparison, and ledger_seq timeline replay.\n"
            "---\n\n"
            "# Research Review Optional Extension Skill (Read-Only)\n\n"
            "0. **Verify Research Archive Identity First**. Before inspecting roadmap, experiments, or timeline, confirm the user has bound an existing research archive in the Research Review panel (or via `lab bind`). Never guess or self-bind across projects; if unbound (`LEDGER_UNBOUND`), stop and let the user select their existing archive in the panel.\n"
            "1. **Strictly read-only**. Use `review_open`, `review_roadmap`, `review_experiments`, `review_timeline`, and `review_source` only for inspection and retrospective review. Never modify ledger records, never approve proposals, and never read `notes/`.\n"
            "2. **No invented causality**. Report items without explicit recorded links as Unlinked (`未关联`). Never infer causality from timestamps alone.\n"
            "3. **No ranking across mismatched scopes**. Keep execution status, artifact verification, and claim citability strictly separate. When dataset, protocol, config, or evidence versions differ or fields are missing, flag the mismatch and do not rank runs.\n"
            "4. **No future leakage in replay**. When replaying an earlier `ledger_seq`, distinguish what was recorded at that sequence from `Later Changes` (`后来发生的变化`) and mark missing historical snapshots as `Cannot Reconstruct` (`无法还原`).\n",
            encoding="utf-8",
        )

    (out / "rules" / "AGENTS.md").write_text(
        "# Research Ledger Workspace Guardrails\n\n"
        "- **Resume or Verify Research Archive Identity First**: At the start of a new conversation in a project workspace, call `binding_resume(workspace_path=\"<current workspace>\")` to automatically resume the user-approved archive anchored by `.research-ledger.json`, same-directory `.research-lab`, or local workspace binding. If unbound, let the user choose the folder and archive name via the Research Archive Identity Card before generating `00~08`. Never guess or self-bind across projects.\n"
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
        "version": "0.3.0",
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

    (out / "skills" / "field-notes" / "SKILL.md").write_text(
        "---\n"
        "name: field-notes\n"
        "description: Optional Field Notes extension discipline — zero-pollution verbatim capture into customizable physical buckets.\n"
        "---\n\n"
        "# Field Notes Optional Extension Skill\n\n"
        "0. **Verify Research Archive Identity First**. Before capturing or reading notes, ensure the user has bound the target research archive via the Research Archive Identity Card (`研究档案身份证`) in the Field Notes panel (or `lab bind`). Never guess or self-bind across projects; if unbound (`LEDGER_UNBOUND`), stop and ask the user to select or create their archive in the panel.\n"
        "1. **Human-initiated capture**. Call `note_capture` only for an explicit save request. Copy only the selected excerpt. Never supply `summary`, `analysis`, `interpretation`, or `tags`. Omit the bucket unless the user chose one. Missing intent stays empty. Never use the question as intent.\n"
        "2. **Original question**. Optionally copy one directly available, permitted triggering question verbatim. Do not reconstruct it, fetch a conversation, or ask extra questions.\n"
        "3. **Confirmation**. Confirm a save in one line with the actual bucket and ID.\n"
        "4. **Open and read**. Use `note_open` to open the panel. Only call `note_pull` for requested records. Default to `include_ai_speculation=false` and show original material, source, recorded user words and context. Treat missing intent as unknown.\n"
        "5. **Analysis**. Only analyze on request. Label possible uses as current suggestions. Never infer past intent from a bucket, excerpt, or project goal. Never write suggestions back as original intent.\n",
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
        "version": "0.3.0",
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

    (out / "skills" / "research-review" / "SKILL.md").write_text(
        "---\n"
        "name: research-review\n"
        "description: Optional read-only Research Review extension — cross-file roadmap, experiment comparison, and ledger_seq timeline replay.\n"
        "---\n\n"
        "# Research Review Optional Extension Skill (Read-Only)\n\n"
        "0. **Verify Research Archive Identity First**. Before inspecting roadmap, experiments, or timeline, confirm the user has bound an existing research archive in the Research Review panel (or via `lab bind`). Never guess or self-bind across projects; if unbound (`LEDGER_UNBOUND`), stop and let the user select their existing archive in the panel.\n"
        "1. **Strictly read-only**. Use `review_open`, `review_roadmap`, `review_experiments`, `review_timeline`, and `review_source` only for inspection and retrospective review. Never modify ledger records, never approve proposals, and never read `notes/`.\n"
        "2. **No invented causality**. Report items without explicit recorded links as Unlinked (`未关联`). Never infer causality from timestamps alone.\n"
        "3. **No ranking across mismatched scopes**. Keep execution status, artifact verification, and claim citability strictly separate. When dataset, protocol, config, or evidence versions differ or fields are missing, flag the mismatch and do not rank runs.\n"
        "4. **No future leakage in replay**. When replaying an earlier `ledger_seq`, distinguish what was recorded at that sequence from `Later Changes` (`后来发生的变化`) and mark missing historical snapshots as `Cannot Reconstruct` (`无法还原`).\n",
        encoding="utf-8",
    )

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
