"""Unified `lab` CLI entrypoint for local Git+Skill workflows and human approvals."""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from .adapters import (
    SUPPORTED_CLIENTS,
    build_antigravity_field_notes_plugin_bundle,
    build_antigravity_plugin_bundle,
    build_antigravity_review_plugin_bundle,
    generate_client_config,
)
from .auth import init_auth_tokens, load_auth_tokens
from .db import ResearchLedger
from .evidence_store import EvidenceStore
from .exporter import export_review_pack
from .hashing import file_sha256
from .hooks import install_pre_commit_hook, run_ci_merge_check, validate_working_changes
from .local_service import (
    create_no_terminal_launcher,
    ensure_local_ui_service,
    find_running_service,
    stop_local_ui_service,
)
from .notes import FieldNotesStore, read_clipboard_text
from .project import init_project, reconcile_workspace, sync_append_only_projections
from .remote import RemoteMCPClient
from .render import render_all_readonly_views
from .tui import run_remote_review_tui, run_review_tui
from .vocab import DEFAULT_VOCAB


def _json_out(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _load_ledger(root: str) -> ResearchLedger:
    return ResearchLedger(Path(root))


def run_setup_wizard(
    *,
    project_root: str = ".",
    lang: str | None = None,
    mode: str | None = None,
    with_notes: bool = False,
    with_review: bool = False,
    client: str | None = None,
    transport: str | None = None,
    remote_url: str = "http://127.0.0.1:8765/mcp",
    out_dir: str | None = None,
    non_interactive: bool = False,
    input_fn: Any = input,
    output_fn: Any = print,
) -> dict[str, Any]:
    """Interactive (or flag-driven) setup wizard to choose language, optional extensions, and MCP client."""

    def _ask_choice(prompt_text: str, options: list[tuple[str, str]], default_val: str) -> str:
        output_fn(prompt_text)
        default_idx = 1
        for idx, (val, desc) in enumerate(options, start=1):
            marker = " [default]" if val == default_val else ""
            output_fn(f"  {idx}. {desc}{marker}")
            if val == default_val:
                default_idx = idx
        raw = str(input_fn(f"Select [1-{len(options)}] (Enter={default_idx}): ") or "").strip()
        if not raw:
            return default_val
        if raw.isdigit():
            i = int(raw)
            if 1 <= i <= len(options):
                return options[i - 1][0]
        lower = raw.lower()
        for val, _ in options:
            if val.lower() == lower:
                return val
        return default_val

    # 1. Language selection
    if lang:
        chosen_lang = "en" if lang.lower().startswith("en") else "zh"
    elif non_interactive:
        chosen_lang = "zh"
    else:
        chosen_lang = _ask_choice(
            "\n[1/4] Select language / 选择语言版本:",
            [("zh", "中文 (zh)"), ("en", "English (en)")],
            "zh",
        )

    is_en = chosen_lang == "en"

    # 2. Extension / Mode selection
    if mode:
        chosen_mode = "full" if (with_notes and mode == "core") else mode
    elif with_notes:
        chosen_mode = "full"
    elif non_interactive:
        chosen_mode = "core"
    else:
        chosen_mode = _ask_choice(
            "\n[2/4] Select modules / optional extensions:" if is_en else "\n[2/4] 选择核心功能与可选扩展：",
            [
                (
                    "core",
                    "Core Research Ledger only (recommended default)" if is_en else "仅核心科研账本 Core（默认推荐，不含扩展）",
                ),
                (
                    "full",
                    "Core Research Ledger + Optional Field Notes extension" if is_en else "核心科研账本 + 可选「科研现场笔记」扩展（Field Notes）",
                ),
                (
                    "notes-only",
                    "Standalone Field Notes extension only (no 00~08 ledger)" if is_en else "仅独立启用「科研现场笔记」扩展（不初始化 00~08 账本）",
                ),
            ],
            "core",
        )

    if chosen_mode == "review-only" and with_notes:
        raise ValueError("Use full --with-review or configure separate notes-only and review-only servers.")
    if chosen_mode == "notes-only" and with_review:
        raise ValueError("Use full --with-review or configure separate notes-only and review-only servers.")

    # 3. Client selection
    if client:
        chosen_client = client
    elif non_interactive:
        chosen_client = "codex"
    else:
        client_opts = [(c, c) for c in SUPPORTED_CLIENTS]
        chosen_client = _ask_choice(
            "\n[3/4] Select target AI client:" if is_en else "\n[3/4] 选择要接入的 AI 客户端：",
            client_opts,
            "antigravity",
        )

    # 4. Transport selection
    if transport:
        chosen_transport = transport
    elif non_interactive:
        chosen_transport = "stdio"
    else:
        chosen_transport = _ask_choice(
            "\n[4/4] Select MCP transport:" if is_en else "\n[4/4] 选择 MCP 传输方式：",
            [
                ("stdio", "Local stdio (single machine)" if is_en else "本地 stdio（单机推荐）"),
                ("http", "Streamable HTTP (cross-machine / remote)" if is_en else "Streamable HTTP（跨机协作）"),
            ],
            "stdio",
        )

    result: dict[str, Any] = {
        "lang": chosen_lang,
        "mode": chosen_mode,
        "with_notes": chosen_mode in ("full", "notes-only"),
        "with_review": bool(with_review or chosen_mode == "review-only"),
        "client": chosen_client,
        "transport": chosen_transport,
    }

    if chosen_client == "antigravity" and out_dir:
        base_out = Path(out_dir).resolve()
        bundles: dict[str, str] = {}
        if chosen_mode in ("core", "full"):
            core_dir = base_out / "research-ledger" if (chosen_mode == "full" or with_review) else base_out
            bundles["core_plugin"] = str(
                build_antigravity_plugin_bundle(
                    core_dir,
                    project_root=project_root,
                    transport=chosen_transport,
                    remote_url=remote_url,
                    mode=chosen_mode,
                    with_review=with_review and chosen_transport == "http",
                    lang=chosen_lang,
                )
            )
        if chosen_mode == "notes-only":
            bundles["field_notes_plugin"] = str(
                build_antigravity_field_notes_plugin_bundle(
                    base_out,
                    project_root=project_root,
                    transport=chosen_transport,
                    remote_url=remote_url,
                    lang=chosen_lang,
                )
            )
        # One remote endpoint already exposes all tools enabled on the server.
        if chosen_mode == "review-only" or (with_review and chosen_transport == "stdio"):
            rev_dir = base_out / "research-ledger-review" if chosen_mode in ("core", "full") else base_out
            bundles["review_plugin"] = str(
                build_antigravity_review_plugin_bundle(
                    rev_dir,
                    project_root=project_root,
                    transport=chosen_transport,
                    remote_url=remote_url,
                    lang=chosen_lang,
                )
            )
        result["plugin_bundles"] = bundles
    else:
        result["config"] = generate_client_config(
            chosen_client,
            project_root=project_root,
            transport=chosen_transport,
            remote_url=remote_url,
            mode=chosen_mode,
            with_review=bool(with_review),
            lang=chosen_lang,
        )

    return result


def _cmd_hook_pre_commit(ledger: ResearchLedger) -> int:
    """Run git staged-file guardrail check."""
    res = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=ledger.root,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return 0
    staged = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
    old_contents: dict[str, str] = {}
    new_contents: dict[str, str] = {}
    for rel in staged:
        p = ledger.root / rel
        if p.exists() and p.is_file():
            try:
                new_contents[rel] = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                pass
        head = subprocess.run(
            ["git", "show", f"HEAD:{rel}"],
            cwd=ledger.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if head.returncode == 0:
            old_contents[rel] = head.stdout

    report = validate_working_changes(
        ledger, staged_paths=staged, old_contents=old_contents, new_contents=new_contents
    )
    if not report["ok"]:
        for v in report["violations"]:
            print(f"[pre-commit 拦截] {v['file']} ({v['rule']}): {v['message']}", file=sys.stderr)
        return 1
    return 0


_AGENT_WRITES = {
    "save-discussion": "save_discussion", "draft-plan": "draft_plan",
    "record-batch": "record_batch", "record-claim": "record_claim",
}
_LOCAL_TOOLS = (
    *_AGENT_WRITES.values(), "list_timeline_groups", "get_plan", "get_current_status", "list_evidence", "read_evidence_slice",
    "propose_gated_change", "list_pending_proposals", "review_experiments", "review_timeline",
    "review_source", "review_roadmap", "note_capture", "note_pull",
)


def _agent_call(ledger: ResearchLedger, args: argparse.Namespace) -> dict[str, Any]:
    """Share MCP dispatch and permissions. No arbitrary RPC, role or credential overrides."""
    from .mcp_server import LedgerMCPServer

    name = args.tool
    server = LedgerMCPServer(ledger, mode="full", with_review=True, default_role="agent")
    spec = next(t for t in server.tool_definitions() if t["name"] == name)
    if args.schema:
        return spec
    data = {}
    if args.input:
        raw = sys.stdin.buffer.read() if args.input == "-" else Path(args.input).read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
    schema = spec["inputSchema"]
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    missing = set(schema.get("required", [])) - data.keys()
    extra = data.keys() - schema["properties"].keys()
    if missing or extra or "approval_receipt" in data:
        raise ValueError(f"Missing {sorted(missing)}, unknown {sorted(extra)}. No approval receipts. See --schema")
    kinds = {"string": (str,), "object": (dict,), "array": (list,), "boolean": (bool,),
             "integer": (int,), "number": (int, float)}
    for key, value in data.items():
        rule = schema["properties"][key]
        if rule.get("type") in kinds and type(value) not in kinds[rule["type"]]:
            raise ValueError(f"Invalid type for {key}")
        if "enum" in rule and value not in rule["enum"]:
            raise ValueError(f"Invalid value for {key}")
    return server.call_tool(name, data)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lab", description="Research Ledger (V2.1) CLI")
    p.add_argument("--root", default=None, help="Explicit project root directory (auto-resolves via ancestor archive or workspace binding if omitted)")
    p.add_argument(
        "--expect-project",
        default=None,
        help="Optional anti-mix-write guard: require resolved archive project_name or project_uuid to match this value",
    )
    p.add_argument(
        "--bindings-dir",
        default=None,
        help="Optional override directory for user-local bindings.json",
    )
    sub = p.add_subparsers(dest="command", required=True)

    s_init = sub.add_parser("init", help="Initialize a new research or personal-dev ledger project")
    s_init.add_argument("--name", required=True)
    s_init.add_argument("--objective", required=True)
    s_init.add_argument("--plan", required=True)
    s_init.add_argument("--profile", default="academic-research", choices=["academic-research", "personal-dev"])
    s_init.add_argument(
        "--authority",
        default="git_main_authority",
        choices=["git_main_authority", "mcp_server_authority"],
    )
    s_init.add_argument("--lang", default="zh", choices=["zh", "en"], help="Document & rendered view language")

    sub.add_parser("version", help="Loaded code, package metadata, protocol and template versions")
    doctor = sub.add_parser("doctor", help="Offline, redacted installation checks")
    doctor.add_argument("--config", type=Path, action="append", help="MCP JSON or TOML, repeatable")
    doctor.add_argument("--skills-dir", type=Path, help="Parent of installed skill folders")
    doctor.add_argument("--plugin", type=Path, action="append", help="Plugin manifest, repeatable")
    doctor.add_argument("--service-report", type=Path, help="Offline initialize and tools/list responses")
    update = sub.add_parser("update", help="Check official stable release, never install")
    update.add_argument("--check", action="store_true", required=True)
    lint = sub.add_parser("lint", help="Check declarations or runtime observations without recording or approving")
    target = lint.add_mutually_exclusive_group(required=True)
    target.add_argument("--plan-id")
    target.add_argument("--run-dir", help="Use run_manifest.json and observation.json in this directory")
    target.add_argument("--manifest", help="Run manifest JSON for offline comparison")
    lint.add_argument("--observed", help="Runtime observation JSON, requires --manifest")
    lint.add_argument("--dataset-ref")
    lint.add_argument("--protocol-ref")
    lint.add_argument("--metric-name")
    sub.add_parser("status", help="Show current ledger metadata snapshot")
    history = sub.add_parser("history-link", help="Preview history or interactively confirm a link or undo")
    history.add_argument("--edit", help="UTF-8 JSON scoped rename or merge; requires human confirmation")
    history.add_argument("--batch", action="append", help="Repeat for each selected batch")
    history.add_argument("--tag", help="UTF-8 JSON file containing the four timeline_group fields")
    history.add_argument("--undo", help="Active link event ID to unlink")
    history.add_argument("--at-seq", type=int, help="Expected ledger sequence from preview")
    sub.add_parser("render", help="Deterministically render 08, README, TIMELINE, and 07 index")

    for command, tool in {**_AGENT_WRITES, "call": None}.items():
        op = sub.add_parser(command, help=f"Run {tool or 'a local ledger tool'} as agent with JSON input")
        if tool:
            op.set_defaults(tool=tool)
        else:
            op.add_argument("tool", choices=_LOCAL_TOOLS)
        inputs = op.add_mutually_exclusive_group()
        inputs.add_argument("--input", metavar="FILE", help="UTF-8 JSON object file, or - for stdin")
        inputs.add_argument("--schema", action="store_true", help="Show parameters without executing the tool")

    s_rec = sub.add_parser("reconcile", help="Zero-LLM scan of evidence/runs/**/run_manifest.json (local or --remote)")
    s_rec.add_argument("--readback", action="append", metavar="BATCH",
                       help="Only reconcile named local evidence/runs/BATCH folders and check stored hashes. Repeatable.")
    s_rec.add_argument("--summary", action="store_true", help="Return counts and up to three IDs per category")
    s_rec.add_argument("--remote", default=None, help="Remote Streamable HTTP MCP URL, e.g. http://host:8765/mcp")
    s_rec.add_argument("--token", default=None, help="Bearer token for remote reconcile (or RESEARCH_LEDGER_TOKEN)")
    s_rec.add_argument("--source-host", default=None, help="Logical source host name recorded for artifacts")

    s_reb = sub.add_parser("rebuild", help="Rebuild local SQLite from Git main history (git_main_authority)")
    s_reb.add_argument("--ref", default=None, help="Authoritative Git branch/ref (defaults to main)")
    s_reb.add_argument("--require-git-main", action="store_true", help="Fail if Git main commit history is unavailable")

    sub.add_parser("merge-check", help="Run CI merge-check validation")
    sub.add_parser("install-hooks", help="Install local early-guardrail pre-commit Git hook")
    sub.add_parser("hook-pre-commit", help="Internal pre-commit hook handler")

    s_rev = sub.add_parser("review", help="Open zero-port interactive terminal approval panel (local or --remote)")
    s_rev.add_argument("--gui", action="store_true", help="Open the local human review window")
    s_rev.add_argument("--approver", default="human_pi")
    s_rev.add_argument("--remote", default=None, help="Remote Streamable HTTP MCP URL, e.g. http://host:8765/mcp")
    s_rev.add_argument("--token", default=None, help="human_approver Bearer token (auto-loads from .research-lab/auth_tokens.json if omitted)")

    s_auth = sub.add_parser("auth", help="Manage role-isolated MCP authentication tokens")
    auth_sub = s_auth.add_subparsers(dest="auth_cmd", required=True)
    auth_init = auth_sub.add_parser("init", help="Generate random role tokens into gitignored .research-lab/auth_tokens.json")
    auth_init.add_argument("--overwrite", action="store_true")

    s_wiz = sub.add_parser(
        "setup",
        help="Interactive setup wizard: choose language (zh/en), optional extensions (Field Notes / Research Review), and AI client",
    )
    s_wiz.add_argument("--lang", default=None, choices=["zh", "en"])
    s_wiz.add_argument("--mode", default=None, choices=["core", "full", "notes-only", "review-only"])
    s_wiz.add_argument("--with-notes", action="store_true", help="Enable optional Field Notes extension")
    s_wiz.add_argument("--with-review", action="store_true", help="Enable optional read-only Research Review extension")
    s_wiz.add_argument("--client", default=None, choices=list(SUPPORTED_CLIENTS))
    s_wiz.add_argument("--transport", default=None, choices=["stdio", "http"])
    s_wiz.add_argument("--url", default="http://127.0.0.1:8765/mcp")
    s_wiz.add_argument("--out-dir", default=None, help="Output directory when exporting Antigravity plugin bundle(s)")
    s_wiz.add_argument("--multi-project", action="store_true", help="Generate multi-project explicit-binding config (--multi-project) instead of fixed --root")
    s_wiz.add_argument("--non-interactive", action="store_true", help="Skip prompts and use flags/defaults")

    for action in ("install", "upgrade", "uninstall"):
        client_parser = sub.add_parser(action, help=f"{action.capitalize()} a managed client plugin")
        client_parser.add_argument("client", choices=["codex", "antigravity"])
        client_parser.add_argument("--lang", choices=["zh", "en"], default="en")
        if action != "uninstall":
            client_parser.add_argument("--mode", choices=["core", "full"], help="New: core. Upgrade: retain current mode.")
        client_parser.add_argument("--uv", action="store_true", help="Launch MCP via a version-pinned uv tool")

    s_setup = sub.add_parser("setup-client", help="Generate verified MCP config for a target client")
    s_setup.add_argument("client", choices=list(SUPPORTED_CLIENTS))
    s_setup.add_argument("--transport", default="stdio", choices=["stdio", "http"])
    s_setup.add_argument("--url", default="http://127.0.0.1:8765/mcp")
    s_setup.add_argument("--mode", default="core", choices=["core", "full", "notes-only", "review-only"])
    s_setup.add_argument("--with-notes", action="store_true", help="Enable optional Field Notes extension alongside core")
    s_setup.add_argument("--with-review", action="store_true", help="Enable optional read-only Research Review extension")
    s_setup.add_argument("--lang", default="zh", choices=["zh", "en"])
    s_setup.add_argument("--out-dir", default=None, help="Output dir when generating Antigravity plugin bundle")
    s_setup.add_argument("--multi-project", action="store_true", help="Generate multi-project explicit-binding config (--multi-project) instead of fixed --root")

    s_bundle = sub.add_parser("bundle", help="Build a self-upload plugin, MCP config, and skill ZIP bundle for desktop clients")
    s_bundle.add_argument("client", choices=["traework", "workbuddy", "codebuddy"])
    s_bundle.add_argument("--out", required=True, type=Path, help="Output directory for the generated client bundle")
    s_bundle.add_argument("--lang", default="zh", choices=["zh", "en"])
    s_bundle.add_argument("--uv", action="store_true", help="Launch MCP via version-pinned uvx instead of current Python")
    s_bundle.add_argument("--fixed-root", action="store_true", help="Lock MCP to --root instead of multi-project explicit binding")

    sub.add_parser("glossary", help="Print bilingual (ZH/EN) <-> Machine Enum glossary")

    s_prop = sub.add_parser("propose", help="Submit or update a pending gated proposal by topic_key")
    s_prop.add_argument("--topic", required=True)
    s_prop.add_argument(
        "--event-type",
        required=True,
        choices=DEFAULT_VOCAB.allowed_values("gated_event_type"),
        help="Gated event type",
    )
    s_prop.add_argument("--title", required=True)
    s_prop.add_argument("--scope", required=True)
    s_prop.add_argument(
        "--payload-json",
        required=True,
        help=(
            "JSON object with required keys by --event-type — "
            "activate_dataset_or_protocol: dataset_ref and/or protocol_ref (NOT dataset_id/protocol_id); "
            "change_active_objective: objective_summary and/or plan_summary; "
            "approve_experiment_plan: plan_id, title (plus dataset_ref/protocol_ref/thresholds); "
            "adjudicate_claim_status: claim_id, new_status."
        ),
    )

    s_app = sub.add_parser("approve", help="Approve a proposal by ID and expected content SHA-256")
    s_app.add_argument("--proposal-id", required=True)
    s_app.add_argument("--sha256", required=True)
    s_app.add_argument("--approver", default="human_pi")

    s_bf = sub.add_parser("backfill", help="Append historical backfill entry without approval")
    s_bf.add_argument("--doc-id", required=True)
    s_bf.add_argument("--title", required=True)
    s_bf.add_argument("--body", required=True)
    s_bf.add_argument("--source", required=True)

    s_exp = sub.add_parser("export", help="Export a validated scoped review package")
    s_exp.add_argument("--out", required=True)
    s_exp.add_argument("--mode", default="formal", choices=["formal", "review_with_conflicts"])
    s_exp.add_argument("--pools", nargs="*", default=None)
    s_exp.add_argument("--batches", nargs="*", default=None)
    s_exp.add_argument(
        "--visibility",
        nargs="+",
        default=["public"],
        choices=["public", "holdout_isolated", "blind_restricted"],
        help="Allowed evidence visibilities to include (default: public only)",
    )

    s_jsonl = sub.add_parser("export-jsonl", help="Export SQLite events to JSONL")
    s_jsonl.add_argument("--out", default=None)

    s_mig = sub.add_parser("migrate-authority", help="One-way migration to mcp_server_authority")
    s_mig.add_argument("--to", required=True, choices=["mcp_server_authority"])

    s_ev = sub.add_parser("evidence", help="Evidence registration and push commands")
    ev_sub = s_ev.add_subparsers(dest="ev_cmd", required=True)
    ev_reg = ev_sub.add_parser("register", help="Register an evidence file (local or --remote)")
    ev_reg.add_argument("path")
    ev_reg.add_argument("--id", default=None)
    ev_reg.add_argument("--visibility", default="public", choices=["public", "holdout_isolated", "blind_restricted"])
    ev_reg.add_argument("--summary-json", default="{}")
    ev_reg.add_argument("--new-version", action="store_true", help="Mint a new @vN version if content changed for existing ID")
    ev_reg.add_argument("--remote", default=None, help="Remote Streamable HTTP MCP URL")
    ev_reg.add_argument("--token", default=None, help="Bearer token for remote upload")
    ev_reg.add_argument("--source-host", default=None)
    ev_push = ev_sub.add_parser("push", help="Push a local_only >20MB artifact to local or --remote central store")
    ev_push.add_argument("evidence_id")
    ev_push.add_argument("path")
    ev_push.add_argument("--remote", default=None, help="Remote Streamable HTTP MCP URL, e.g. http://host:8765/mcp")
    ev_push.add_argument("--token", default=None, help="Bearer token for remote push (or RESEARCH_LEDGER_TOKEN)")

    s_note = sub.add_parser("note", help="Field Notes: zero-pollution cognitive snapshots & customizable buckets")
    s_note.add_argument(
        "--standalone",
        action="store_true",
        help="Explicitly allow creating a standalone notes/ folder outside any initialized research archive",
    )
    note_sub = s_note.add_subparsers(dest="note_cmd", required=True)

    n_clip = note_sub.add_parser("clip", help="Capture verbatim text directly from system clipboard (0 LLM)")
    n_clip.add_argument("-b", "--bucket", default=None, help="Bucket ID, alias, or label (defaults to Unclassified)")
    n_clip.add_argument("-m", "--intent", default="", help="Optional short verbatim human intent")
    n_clip.add_argument("-s", "--source", default="", help="Source AI / tool (e.g. Claude, Gemini, GPT, DeepSeek)")
    n_clip.add_argument("--prompt", action="append", default=[], help="Optional verbatim user prompt (repeatable)")
    n_clip.add_argument("--trigger", default="", help="Optional IF-THEN memo for conditional reserve")

    n_add = note_sub.add_parser("add", help="Capture verbatim excerpt from --text, --file, or --from-clipboard")
    n_add.add_argument("--text", default=None, help="Verbatim excerpt text")
    n_add.add_argument("--file", default=None, help="Read verbatim excerpt from a file")
    n_add.add_argument("--from-clipboard", action="store_true", help="Read verbatim excerpt from system clipboard")
    n_add.add_argument("-b", "--bucket", default=None, help="Bucket ID, alias, or label (defaults to Unclassified)")
    n_add.add_argument("-m", "--intent", default="")
    n_add.add_argument("-s", "--source", default="")
    n_add.add_argument("--prompt", action="append", default=[])
    n_add.add_argument("--trigger", default="")
    n_add.add_argument("--origin-ref", default="")

    for cmd_name in ("pull", "list"):
        n_pull = note_sub.add_parser(cmd_name, help="Pull Field Notes by bucket/status/keyword/node")
        n_pull.add_argument("-b", "--bucket", default=None)
        n_pull.add_argument("--status", default=None, choices=["raw", "linked", "consumed", "archived"])
        n_pull.add_argument("--node", default=None)
        n_pull.add_argument("-q", "--query", default=None)
        n_pull.add_argument("--min-seq", type=int, default=None)
        n_pull.add_argument("--max-seq", type=int, default=None)
        n_pull.add_argument("--limit", type=int, default=20)
        n_pull.add_argument("--include-archived", action="store_true")

    n_mark = note_sub.add_parser("mark", help="Move bucket or update frontmatter status/nodes without altering body")
    n_mark.add_argument("note_id")
    n_mark.add_argument("-b", "--bucket", default=None)
    n_mark.add_argument("--status", default=None, choices=["raw", "linked", "consumed", "archived"])
    n_mark.add_argument("--add-node", action="append", default=[])
    n_mark.add_argument("--trigger", default=None)

    n_prom = note_sub.add_parser("promote", help="Promote a mature Field Note into a formal 04 draft or proposal")
    n_prom.add_argument("note_id")
    n_prom.add_argument("--to", required=True, choices=["draft_plan", "proposal"])
    n_prom.add_argument("--title", required=True)
    n_prom.add_argument("--plan-id", default=None)
    n_prom.add_argument("--topic", default=None)
    n_prom.add_argument("--event-type", default=None)
    n_prom.add_argument("--scope", default=None)
    n_prom.add_argument("--payload-json", default="{}")

    n_bkt = note_sub.add_parser("bucket", help="Manage customizable physical Field Notes buckets")
    bkt_sub = n_bkt.add_subparsers(dest="bucket_cmd", required=True)
    bkt_sub.add_parser("list", help="List configured physical buckets")
    b_add = bkt_sub.add_parser("add", help="Create a new custom physical bucket")
    b_add.add_argument("--id", default=None)
    b_add.add_argument("--label", required=True)
    b_add.add_argument("--label-en", default=None)
    b_add.add_argument("--alias", default=None)
    b_add.add_argument("--desc", default="")
    b_edit = bkt_sub.add_parser("edit", help="Edit or rename an existing bucket")
    b_edit.add_argument("bucket_ref")
    b_edit.add_argument("--label", default=None)
    b_edit.add_argument("--label-en", default=None)
    b_edit.add_argument("--alias", default=None)
    b_edit.add_argument("--desc", default=None)
    b_edit.add_argument("--rename-id", default=None)
    b_del = bkt_sub.add_parser("delete", help="Delete a non-system bucket (migrates notes to archive_discarded by default)")
    b_del.add_argument("bucket_ref")
    b_del.add_argument("--move-to", default="archive_discarded")

    n_ui = note_sub.add_parser("ui", help="B+C local loopback web UI for Field Notes (reuse or cold-start on demand)")
    n_ui.add_argument("--open", action="store_true", help="Open the local Field Notes URL in your browser")
    n_ui.add_argument("--stop", action="store_true", help="Stop the running Field Notes local service for this project")
    n_ui.add_argument("--status", action="store_true", help="Check whether a Field Notes local service is running")
    n_ui.add_argument("--port", type=int, default=0, help="Loopback port (0 = auto free port)")
    n_ui.add_argument("--idle-timeout", type=float, default=900.0, help="Idle auto-exit timeout in seconds")
    n_ui.add_argument("--lang", default=None, choices=["zh", "en"])
    n_ui.add_argument("--runtime-dir", default=None, help="Override user-private runtime registry directory")
    n_ui.add_argument("--create-launcher", default=None, help="Write a no-terminal click-to-launch shortcut in this directory")

    s_rev_ui = sub.add_parser(
        "review-ui",
        help="Optional read-only Research Review local browser window (Roadmap, Experiments & Compare, Decision Timeline Replay)",
    )
    s_rev_ui.add_argument("--open", action="store_true", help="Open the local Research Review URL in your browser")
    s_rev_ui.add_argument("--stop", action="store_true", help="Stop the running Research Review local service for this project")
    s_rev_ui.add_argument("--status", action="store_true", help="Check whether a Research Review local service is running")
    s_rev_ui.add_argument("--port", type=int, default=0, help="Loopback port (0 = auto free port)")
    s_rev_ui.add_argument("--idle-timeout", type=float, default=900.0, help="Idle auto-exit timeout in seconds")
    s_rev_ui.add_argument("--lang", default=None, choices=["zh", "en"])
    s_rev_ui.add_argument(
        "--role",
        default="human_approver",
        choices=["human_approver", "agent", "evaluator", "blind_reviewer"],
        help="Visibility scope for read-only evidence display (never grants write/approval in review-ui)",
    )
    s_rev_ui.add_argument("--runtime-dir", default=None, help="Override user-private runtime registry directory")
    s_rev_ui.add_argument("--create-launcher", default=None, help="Write a no-terminal click-to-launch shortcut in this directory")

    s_bind = sub.add_parser(
        "bind",
        help="Manage user-local multi-project ledger registry & workspace bindings (workspace anchors may be written inside projects)",
    )
    s_bind.add_argument("--bindings-dir", default=None, help="Override user-private bindings directory")
    bind_sub = s_bind.add_subparsers(dest="bind_cmd", required=True)
    bind_sub.add_parser("status", help="Show user-local bindings.json path, known ledgers, and active session/workspace bindings")
    bind_sub.add_parser("list", help="List known ledger folders with live read-only status")
    create = bind_sub.add_parser("create", help="Create an empty-target archive and persist its approved workspace anchor")
    create.add_argument("--workspace", required=True)
    create.add_argument("--ledger", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--profile", required=True, choices=["academic-research", "personal-dev"])
    create.add_argument("--lang", default="zh", choices=["zh", "en"])
    create.add_argument("--objective", default="")
    create.add_argument("--plan", default="")
    b_add = bind_sub.add_parser("add", help="Register an existing initialized ledger folder in the local picker")
    b_add.add_argument("path", help="Path to an initialized research ledger folder")
    b_rm = bind_sub.add_parser("remove", help="Remove a folder from the local picker (never deletes ledger files)")
    b_rm.add_argument("path", help="Path to remove from known ledgers")
    b_ws = bind_sub.add_parser("workspace", help="Bind a workspace directory to a ledger folder locally")
    b_ws.add_argument("workspace_dir", help="Workspace directory path")
    b_ws.add_argument("--ledger", required=True, help="Target initialized ledger folder")
    b_ws.add_argument("--task", default=None, help="Optional plan_id task link")
    b_ws.add_argument(
        "--inherit",
        action="store_true",
        help="Allow new sessions in this workspace to inherit the bound ledger automatically",
    )
    b_ws.add_argument(
        "--write-anchor",
        action="store_true",
        help="Write a minimal .research-ledger.json anchor (project_uuid + project_name only) into the workspace root",
    )
    b_cws = bind_sub.add_parser("clear-workspace", help="Remove the workspace binding for a workspace directory")
    b_cws.add_argument("workspace_dir", help="Workspace directory path")

    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in ("install", "upgrade", "uninstall"):
        import subprocess
        from .installer import manage
        try:
            _json_out(manage(args.command, args.client, args.lang, args.uv, mode=getattr(args, "mode", None)))
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            parser.error(str(exc))
        return 0

    if args.command in ("version", "doctor", "update"):
        from .versions import version_info, doctor, check_update
        if args.command == "doctor":
            report = doctor(args.config, args.skills_dir, args.plugin, args.service_report)
            git_dir = Path(args.root or ".") / ".git"
            if git_dir.is_dir():
                hook = git_dir / "hooks" / "pre-commit"
                report["local_pre_commit"] = (
                    "present (contents and activation not checked)" if hook.exists()
                    else "absent (optional: lab install-hooks)"
                )
            _json_out(report)
        elif args.command == "update":
            _json_out(check_update())
        else:
            _json_out(version_info())
        return 0

    if args.command in ("setup", "setup-client"):
        if args.mode == "notes-only" and args.with_review:
            parser.error("--mode notes-only cannot enable review. Use --mode full --with-review or separate servers.")
        if args.mode == "review-only" and args.with_notes:
            parser.error("--mode review-only cannot enable notes. Use --mode full --with-review or separate servers.")

    if args.command == "bind":
        from .bindings import BindingContext, UserBindingStore

        store = UserBindingStore(config_dir=args.bindings_dir)
        if args.bind_cmd == "status":
            _json_out({"bindings_path": str(store.bindings_path), **store.list_all_bindings()})
            return 0
        if args.bind_cmd == "list":
            _json_out({"bindings_path": str(store.bindings_path), "known_ledgers": store.list_known_ledgers()})
            return 0
        if args.bind_cmd == "create":
            _json_out(store.create_and_bind(
                BindingContext(), args.ledger, scope="workspace", workspace_root=args.workspace,
                project_name=args.name, profile_name=args.profile, lang=args.lang,
                objective_summary=args.objective, plan_summary=args.plan,
            ))
            return 0
        if args.bind_cmd == "add":
            _json_out(store.register_ledger(args.path))
            return 0
        if args.bind_cmd == "remove":
            _json_out({"removed": store.remove_known_ledger(args.path), "path": str(Path(args.path).resolve())})
            return 0
        if args.bind_cmd == "workspace":
            ctx = BindingContext(host_workspace_root=str(Path(args.workspace_dir).resolve()), workspace_source="cli")
            _json_out(
                store.bind(
                    ctx,
                    args.ledger,
                    scope="workspace",
                    task_plan_id=args.task,
                    inherit_new_sessions=bool(args.inherit),
                    write_anchor=bool(args.write_anchor),
                )
            )
            return 0
        if args.bind_cmd == "clear-workspace":
            ctx = BindingContext(host_workspace_root=str(Path(args.workspace_dir).resolve()), workspace_source="cli")
            _json_out(store.unbind(ctx, scope="workspace"))
            return 0
        return 0

    if args.command == "setup":
        res = run_setup_wizard(
            project_root=args.root or ".",
            lang=args.lang,
            mode=args.mode,
            with_notes=args.with_notes,
            with_review=args.with_review,
            client=args.client,
            transport=args.transport,
            remote_url=args.url,
            out_dir=args.out_dir,
            non_interactive=args.non_interactive,
        )
        _json_out(res)
        return 0

    if args.command == "setup-client":
        effective_mode = "full" if (args.with_notes and args.mode == "core") else args.mode
        root_str = args.root or "."
        if args.client == "antigravity" and args.out_dir:
            if effective_mode == "notes-only":
                out_path = build_antigravity_field_notes_plugin_bundle(
                    Path(args.out_dir), project_root=root_str, lang=args.lang,
                    transport=args.transport, remote_url=args.url,
                    multi_project=bool(args.multi_project),
                )
            elif effective_mode == "review-only":
                out_path = build_antigravity_review_plugin_bundle(
                    Path(args.out_dir), project_root=root_str, lang=args.lang,
                    transport=args.transport, remote_url=args.url,
                    multi_project=bool(args.multi_project),
                )
            else:
                out_path = build_antigravity_plugin_bundle(
                    Path(args.out_dir),
                    project_root=root_str,
                    mode=effective_mode,
                    with_review=args.with_review,
                    transport=args.transport,
                    remote_url=args.url,
                    lang=args.lang,
                    multi_project=bool(args.multi_project),
                )
            _json_out(
                {
                    "plugin_bundle": str(out_path),
                    "mode": effective_mode,
                    "with_review": bool(args.with_review or effective_mode == "review-only"),
                    "lang": args.lang,
                    "multi_project": bool(args.multi_project),
                }
            )
        else:
            _json_out(
                generate_client_config(
                    args.client,
                    project_root=root_str,
                    transport=args.transport,
                    remote_url=args.url,
                    mode=effective_mode,
                    with_review=bool(args.with_review),
                    lang=args.lang,
                    multi_project=bool(args.multi_project),
                )
            )
        return 0

    if args.command == "bundle":
        from .client_bundles import build_client_bundle

        _json_out(
            build_client_bundle(
                args.client,
                args.out,
                lang=args.lang,
                uv=bool(args.uv),
                root=Path(args.root) if args.root else None,
                fixed_root=bool(args.fixed_root),
                bindings_dir=args.bindings_dir,
            )
        )
        return 0

    if args.command == "review-ui":
        from .bindings import resolve_cli_workspace_ledger

        resolved_info = resolve_cli_workspace_ledger(
            args.root or ".",
            explicit_root=(args.root is not None),
            bindings_dir=args.bindings_dir,
            expect_project=args.expect_project,
        )
        root_path = Path(resolved_info["root_path"])
        if args.create_launcher:
            lp = create_no_terminal_launcher(
                root_path,
                Path(args.create_launcher),
                app="review",
                lang=args.lang,
                idle_timeout_sec=args.idle_timeout,
                role=args.role,
            )
            _json_out({"launcher": str(lp), "app": "review"})
            return 0
        if args.status:
            found = find_running_service(root_path, app="review", runtime_dir=args.runtime_dir)
            _json_out(found or {"running": False, "app": "review"})
            return 0
        if args.stop:
            _json_out(stop_local_ui_service(root_path, app="review", runtime_dir=args.runtime_dir))
            return 0
        _json_out(
            ensure_local_ui_service(
                root_path,
                app="review",
                lang=args.lang,
                port=args.port,
                idle_timeout_sec=args.idle_timeout,
                role=args.role,
                runtime_dir=args.runtime_dir,
                open_browser=args.open,
            )
        )
        return 0

    if args.command == "note":
        if args.note_cmd == "ui":
            root_path = Path(args.root or ".").resolve()
            if args.create_launcher:
                lp = create_no_terminal_launcher(
                    root_path,
                    Path(args.create_launcher),
                    app="notes",
                    lang=args.lang,
                    idle_timeout_sec=args.idle_timeout,
                )
                _json_out({"launcher": str(lp), "app": "notes"})
                return 0
            if args.status:
                found = find_running_service(root_path, app="notes", runtime_dir=args.runtime_dir)
                _json_out(found or {"running": False, "app": "notes"})
                return 0
            if args.stop:
                _json_out(stop_local_ui_service(root_path, app="notes", runtime_dir=args.runtime_dir))
                return 0
            _json_out(
                ensure_local_ui_service(
                    root_path,
                    app="notes",
                    lang=args.lang,
                    port=args.port,
                    idle_timeout_sec=args.idle_timeout,
                    runtime_dir=args.runtime_dir,
                    open_browser=args.open,
                )
            )
            return 0
        from .bindings import resolve_cli_workspace_ledger

        resolved_note_info = resolve_cli_workspace_ledger(
            args.root or ".",
            explicit_root=(args.root is not None),
            bindings_dir=args.bindings_dir,
            expect_project=args.expect_project,
            allow_existing_notes=True,
            allow_standalone_notes=bool(args.standalone),
        )
        root_path = Path(resolved_note_info["root_path"])
        ledger_opt = ResearchLedger(root_path) if (root_path / ".research-lab" / "ledger.sqlite").exists() else None
        store = FieldNotesStore(root_path, ledger=ledger_opt)
        if args.note_cmd == "clip":
            raw_text = read_clipboard_text()
            _json_out(
                store.capture_note(
                    excerpt_verbatim=raw_text,
                    bucket=args.bucket,
                    human_intent_verbatim=args.intent,
                    user_prompts_verbatim=args.prompt,
                    source_tool=args.source,
                    trigger_condition=args.trigger,
                )
            )
        elif args.note_cmd == "add":
            if args.from_clipboard:
                excerpt = read_clipboard_text()
            elif args.file:
                excerpt = Path(args.file).read_text(encoding="utf-8")
            elif args.text is not None:
                excerpt = args.text
            else:
                excerpt = sys.stdin.read()
            _json_out(
                store.capture_note(
                    excerpt_verbatim=excerpt,
                    bucket=args.bucket,
                    human_intent_verbatim=args.intent,
                    user_prompts_verbatim=args.prompt,
                    source_tool=args.source,
                    origin_ref=args.origin_ref,
                    trigger_condition=args.trigger,
                )
            )
        elif args.note_cmd in ("pull", "list"):
            _json_out(
                store.pull_notes(
                    bucket=args.bucket,
                    status=args.status,
                    linked_node=args.node,
                    query=args.query,
                    min_seq=args.min_seq,
                    max_seq=args.max_seq,
                    limit=args.limit,
                    include_archived=args.include_archived,
                )
            )
        elif args.note_cmd == "mark":
            _json_out(
                store.mark_note(
                    note_id=args.note_id,
                    bucket=args.bucket,
                    status=args.status,
                    add_nodes=args.add_node or None,
                    trigger_condition=args.trigger,
                )
            )
        elif args.note_cmd == "promote":
            res = store.promote_note(
                note_id=args.note_id,
                target=args.to,
                title=args.title,
                plan_id=args.plan_id,
                topic_key=args.topic,
                event_type=args.event_type,
                grant_scope=args.scope,
                payload=json.loads(args.payload_json),
            )
            if ledger_opt is not None:
                sync_append_only_projections(ledger_opt)
            _json_out(res)
        elif args.note_cmd == "bucket":
            if args.bucket_cmd == "list":
                _json_out({"buckets": store.list_buckets(), "last_source_tool": store.get_last_source_tool()})
            elif args.bucket_cmd == "add":
                _json_out(
                    store.create_bucket(
                        bucket_id=args.id,
                        label=args.label,
                        label_en=args.label_en,
                        alias=args.alias,
                        description=args.desc,
                    )
                )
            elif args.bucket_cmd == "edit":
                _json_out(
                    store.update_bucket(
                        bucket_ref=args.bucket_ref,
                        label=args.label,
                        label_en=args.label_en,
                        alias=args.alias,
                        description=args.desc,
                        new_id=args.rename_id,
                    )
                )
            elif args.bucket_cmd == "delete":
                _json_out(store.delete_bucket(bucket_ref=args.bucket_ref, move_notes_to=args.move_to))
        return 0

    if args.command == "glossary":
        print(DEFAULT_VOCAB.export_glossary_markdown())
        return 0

    if args.command == "auth":
        if args.auth_cmd == "init":
            tokens = init_auth_tokens(Path(args.root or "."), overwrite=args.overwrite)
            _json_out(
                {
                    "status": "initialized",
                    "warning": "Keep auth_tokens.json private and NEVER commit it to Git.",
                    "roles": list(tokens.keys()),
                }
            )
        return 0

    if args.command == "init":
        ledger = init_project(
            Path(args.root or "."),
            project_name=args.name,
            objective_summary=args.objective,
            plan_summary=args.plan,
            profile_name=args.profile,
            authority_mode=args.authority,
            lang=args.lang,
        )
        _json_out({"initialized": str(ledger.root), "meta": ledger.get_meta_snapshot()})
        return 0

    if args.command in ("rebuild", "install-hooks", "hook-pre-commit", "merge-check"):
        ledger = _load_ledger(args.root or ".")
    else:
        from .bindings import resolve_cli_workspace_ledger

        resolved_ledger_info = resolve_cli_workspace_ledger(
            args.root or ".",
            explicit_root=(args.root is not None),
            bindings_dir=args.bindings_dir,
            expect_project=args.expect_project,
        )
        ledger = _load_ledger(resolved_ledger_info["root_path"])

    if args.command == "status":
        _json_out(ledger.get_meta_snapshot())
    elif args.command == "lint":
        if any(v is not None and not v.strip() for v in
               (args.plan_id, args.dataset_ref, args.protocol_ref, args.metric_name)):
            _json_out({"error": "Blank reference or plan ID"})
            return 1
        if args.run_dir is not None:
            if args.observed is not None or not args.run_dir.strip():
                _json_out({"error": "Use --run-dir alone or --manifest with --observed"})
                return 1
            root = Path(args.run_dir)
            args.manifest = root / "run_manifest.json"
            observation = root / "observation.json"
            args.observed = observation if observation.is_file() else None
        if args.manifest:
            from .runtime_audit import lint_files
            if args.dataset_ref or args.protocol_ref:
                _json_out({"error": "Use dataset_ref and protocol_ref from the manifest"})
                return 1
            try:
                report = lint_files(ledger, args.manifest, args.observed, args.metric_name)
            except (ValueError, OSError, RecursionError) as exc:
                _json_out({"error": type(exc).__name__, "message": "Check manifest and observation inputs"})
                return 1
        elif args.observed:
            _json_out({"error": "--observed requires --manifest"})
            return 1
        else:
            report = ledger.check_run_refs(args.plan_id, args.dataset_ref, args.protocol_ref, args.metric_name)
        states = {item["status"] for item in report["checks"].values()}
        code = 2 if "fail" in states else 3 if "unknown" in states or not report["plan_status"] else 0
        _json_out(dict(report, exit_code=code))
        return code
    elif args.command == "history-link":
        import uuid as _uuid

        from .errors import LedgerError
        from .group_directory import directory as _group_directory
        from .group_directory import scope as _group_scope
        from .group_directory import valid as _valid_label
        from .timeline_history import prepare, preview

        def _prompt_interactive_tag(events_list, proj_uuid, cur_seq, batch_ids):
            selected = set(batch_ids)
            if len(selected) < 2 or len(selected) != len(batch_ids):
                raise ValueError("Select at least two distinct candidate runs")
            prev = preview(events_list, proj_uuid, cur_seq, project_name=state["meta"].get("project_name"))
            matched = None
            for cand in prev["candidates"]:
                if sum(1 for m in cand["members"] if m["batch_id"] in selected) == len(selected):
                    matched = cand
                    break
            if matched is None:
                raise ValueError("Select unlinked runs from one candidate only")
            cand_scope = matched["scope"]
            rows, _ = _group_directory(events_list, proj_uuid, cur_seq, cand_scope["plan_id"])
            rows = [r for r in rows if _group_scope(r) == _group_scope(cand_scope)]
            tasks_map = {}
            for r in rows:
                tasks_map.setdefault(r["task_id"], r["task_title"])
            task_list = list(tasks_map.items())
            suggested_task = matched.get("display_title") or cand_scope["plan_id"]
            if task_list:
                print("已有任务 / Existing tasks:", file=sys.stderr)
                for i, (tid, ttitle) in enumerate(task_list, start=1):
                    print(f"  [{i}] {ttitle} ({tid})", file=sys.stderr)
                print("  [0] 新建任务 / Create new task", file=sys.stderr)
                choice = input("选择任务编号，或直接输入新任务名称 / Pick task # or enter new task title: ").strip()
            else:
                choice = input(
                    f"输入任务名称（留空使用「{suggested_task}」） / Task title [{suggested_task}]: "
                ).strip() or suggested_task
            if choice.isdigit() and 1 <= int(choice) <= len(task_list):
                tid, ttitle = task_list[int(choice) - 1]
            else:
                if choice == "0" or not choice:
                    ttitle = input(
                        f"输入新任务名称（留空使用「{suggested_task}」） / New task title [{suggested_task}]: "
                    ).strip() or suggested_task
                else:
                    ttitle = choice
                if not _valid_label(ttitle):
                    raise ValueError("Supply a valid nonblank task title")
                tid = f"tt-{_uuid.uuid4().hex[:12]}"

            groups_map = {}
            for r in rows:
                if r["task_id"] == tid:
                    groups_map.setdefault(r["group_id"], r["group_title"])
            group_list = list(groups_map.items())
            default_group = "常规验证"
            if group_list:
                print("已有验证组 / Existing groups:", file=sys.stderr)
                for i, (gid, gtitle) in enumerate(group_list, start=1):
                    print(f"  [{i}] {gtitle} ({gid})", file=sys.stderr)
                print("  [0] 新建验证组 / Create new group", file=sys.stderr)
                gchoice = input("选择验证组编号，或直接输入新名称 / Pick group # or enter new group title: ").strip()
            else:
                gchoice = input(
                    f"输入验证组名称（留空使用「{default_group}」） / Group title [{default_group}]: "
                ).strip() or default_group
            if gchoice.isdigit() and 1 <= int(gchoice) <= len(group_list):
                gid, gtitle = group_list[int(gchoice) - 1]
            else:
                if gchoice == "0" or not gchoice:
                    gtitle = input(
                        f"输入新验证组名称（留空使用「{default_group}」） / New group title [{default_group}]: "
                    ).strip() or default_group
                else:
                    gtitle = gchoice
                if not _valid_label(gtitle):
                    raise ValueError("Supply a valid nonblank group title")
                gid = f"tg-{_uuid.uuid4().hex[:12]}"
            return dict(task_id=tid, task_title=ttitle, group_id=gid, group_title=gtitle)

        try:
            state = ledger.fetch_all_state()
            uuid = state["meta"].get("project_uuid")
            seq = state["meta"]["ledger_seq"]
            if not (args.batch or args.tag or args.undo or args.edit):
                _json_out(preview(state["events"], uuid, seq if args.at_seq is None
                                  else max(0, min(seq, args.at_seq)),
                                  project_name=state["meta"].get("project_name")))
                return 0
            if not uuid or uuid != args.expect_project or args.at_seq != seq:
                raise ValueError("Preview again. Supply exact --expect-project UUID and --at-seq")
            if args.edit:
                from .group_directory import prepare_edit
                if args.batch or args.tag or args.undo:
                    raise ValueError("Use --edit separately")
                edit = json.loads(Path(args.edit).read_text(encoding="utf-8-sig"))
                proposal = prepare_edit(state["events"], uuid, edit, ledger.profile.profile_name=="academic-research")
            else:
                if args.tag:
                    tag = json.loads(Path(args.tag).read_text(encoding="utf-8-sig"))
                elif args.batch and not args.undo:
                    if not sys.stdin.isatty() or not sys.stdout.isatty():
                        raise ValueError("Interactive terminal required. Supply --tag or run in an interactive terminal")
                    tag = _prompt_interactive_tag(state["events"], uuid, seq, args.batch)
                else:
                    tag = None
                proposal = prepare(state["events"], uuid, batch_ids=args.batch, timeline_group=tag, undo=args.undo)
            _json_out({"operation": edit["operation"] if args.edit else ("unlink" if args.undo else "link"), "preview": proposal})
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ValueError("Interactive terminal required. Nothing written")
            prompt = edit["operation"].upper() if args.edit else ("UNLINK" if args.undo else "LINK")
            if input(f"仅改变时间线分组 / Navigation only. Type {prompt} to confirm: ") != prompt:
                _json_out({"cancelled": True})
                return 0
            _json_out(ledger.confirm_history_link(proposal, actor="human_approver"))
        except (LedgerError, ValueError, OSError, EOFError) as exc:
            _json_out({"error": type(exc).__name__, "message": str(exc)})
            return 1
    elif args.command in _AGENT_WRITES or args.command == "call":
        from .errors import LedgerError

        try:
            _json_out(_agent_call(ledger, args))
        except (LedgerError, ValueError, OSError) as exc:
            _json_out({"error": type(exc).__name__, "message": str(exc)})
            return 1
    elif args.command == "render":
        written = sync_append_only_projections(ledger)
        views = render_all_readonly_views(ledger)
        _json_out({"appended": written, "views": {k: str(v) for k, v in views.items()}})
    elif args.command == "reconcile":
        remote_url = args.remote or os.environ.get("RESEARCH_LEDGER_REMOTE_URL")
        if args.readback:
            from .errors import LedgerError

            if remote_url or args.summary or not args.expect_project:
                _json_out({"error": "Local --readback requires --expect-project and excludes --remote and --summary"})
                return 1
            try:
                result = reconcile_workspace(ledger, readback=args.readback, source_host=args.source_host)
            except (LedgerError, OSError, ValueError, KeyError, TypeError) as exc:
                message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                _json_out({"error": message, "warning": "Check for partial writes before retrying"})
                return 1
            _json_out(result)
            return 0
        tok = None
        if remote_url:
            tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(ledger.root)["agent"]
        _json_out(
            reconcile_workspace(
                ledger,
                summary=args.summary,
                remote_url=remote_url,
                auth_token=tok,
                source_host=args.source_host,
            )
        )
    elif args.command == "rebuild":
        res = ledger.rebuild_from_git_events(git_ref=args.ref, require_git_main=args.require_git_main)
        render_all_readonly_views(ledger)
        _json_out(res)
    elif args.command == "merge-check":
        rep = run_ci_merge_check(ledger)
        _json_out(rep)
        return 0 if rep["ok"] else 1
    elif args.command == "install-hooks":
        try:
            hp = install_pre_commit_hook(ledger)
        except FileExistsError:
            parser.error("Existing pre-commit hook preserved. Integrate lab hook-pre-commit manually.")
        _json_out({"installed_hook": str(hp)})
    elif args.command == "hook-pre-commit":
        return _cmd_hook_pre_commit(ledger)
    elif args.command == "review":
        if args.gui:
            if args.remote or args.token:
                parser.error("--gui only supports local review without remote credentials")
            from .review_gui import run_gui

            run_gui(ledger, args.approver)
            return 0
        if args.remote:
            tok = args.token or load_auth_tokens(ledger.root)["human_approver"]
            stats = run_remote_review_tui(
                remote_url=args.remote,
                human_token=tok,
                approver_id=args.approver,
            )
        else:
            stats = run_review_tui(ledger, approver_id=args.approver)
        _json_out(stats)
    elif args.command == "propose":
        res = ledger.submit_gated_change(
            topic_key=args.topic,
            event_type=args.event_type,
            title=args.title,
            grant_scope=args.scope,
            payload=json.loads(args.payload_json),
        )
        render_all_readonly_views(ledger)
        _json_out(res)
    elif args.command == "approve":
        res = ledger.approve_proposal(
            proposal_id=args.proposal_id,
            expected_content_sha256=args.sha256,
            approver_id=args.approver,
            role="human_approver",
            verification_source="local_cli",
        )
        sync_append_only_projections(ledger)
        _json_out(res)
    elif args.command == "backfill":
        res = ledger.append_history_backfill(
            doc_id=args.doc_id, title=args.title, body=args.body, source_ref=args.source
        )
        sync_append_only_projections(ledger)
        _json_out(res)
    elif args.command == "export":
        res = export_review_pack(
            ledger,
            Path(args.out),
            scope_pools=args.pools,
            scope_batches=args.batches,
            mode=args.mode,
            allowed_visibilities=args.visibility,
        )
        _json_out(res)
    elif args.command == "export-jsonl":
        out = ledger.export_jsonl(Path(args.out) if args.out else None)
        _json_out({"exported": str(out)})
    elif args.command == "migrate-authority":
        _json_out(ledger.migrate_authority(args.to))
    elif args.command == "evidence":
        store = EvidenceStore(ledger)
        if args.ev_cmd == "register":
            on_change = "new_version" if args.new_version else "error"
            remote_url = args.remote or os.environ.get("RESEARCH_LEDGER_REMOTE_URL")
            if remote_url:
                tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(ledger.root)["agent"]
                src = Path(args.path).resolve()
                size_bytes = src.stat().st_size
                sha_hex = file_sha256(src)
                summary = json.loads(args.summary_json)
                summary.setdefault("filename", src.name)
                summary.setdefault("size_bytes", size_bytes)
                summary.setdefault("suffix", src.suffix.lower())
                host = args.source_host or socket.gethostname()
                with RemoteMCPClient(remote_url, bearer_token=tok) as client:
                    tool_args: dict[str, Any] = {
                        "evidence_id": args.id,
                        "filename": src.name,
                        "visibility": args.visibility,
                        "sha256": sha_hex,
                        "size_bytes": size_bytes,
                        "source_host": host,
                        "summary": summary,
                        "on_content_change": on_change,
                    }
                    if size_bytes <= ledger.profile.evidence_auto_host_max_bytes:
                        tool_args["content_base64"] = base64.b64encode(src.read_bytes()).decode("ascii")
                    _json_out(client.call_tool("upload_evidence", tool_args))
            else:
                _json_out(
                    store.register_file(
                        source_path=Path(args.path),
                        evidence_id=args.id,
                        visibility=args.visibility,
                        summary=json.loads(args.summary_json),
                        source_host=args.source_host,
                        on_content_change=on_change,
                    )
                )
        elif args.ev_cmd == "push":
            remote_url = args.remote or os.environ.get("RESEARCH_LEDGER_REMOTE_URL")
            if remote_url:
                tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(ledger.root)["agent"]
                client = RemoteMCPClient(remote_url, bearer_token=tok)
                _json_out(client.push_evidence_file(evidence_id=args.evidence_id, source_path=Path(args.path)))
            else:
                _json_out(store.push_local_evidence(evidence_id=args.evidence_id, source_path=Path(args.path)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
