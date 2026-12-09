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

from .adapters import SUPPORTED_CLIENTS, build_antigravity_plugin_bundle, generate_client_config
from .auth import init_auth_tokens, load_auth_tokens
from .db import ResearchLedger
from .evidence_store import EvidenceStore
from .exporter import export_review_pack
from .hashing import file_sha256
from .hooks import install_pre_commit_hook, run_ci_merge_check, validate_working_changes
from .project import init_project, reconcile_workspace, sync_append_only_projections
from .remote import RemoteMCPClient
from .render import render_all_readonly_views
from .tui import run_remote_review_tui, run_review_tui
from .vocab import DEFAULT_VOCAB


def _json_out(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _load_ledger(root: str) -> ResearchLedger:
    return ResearchLedger(Path(root))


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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="lab", description="Research Ledger (V2.1) CLI")
    p.add_argument("--root", default=".", help="Project root directory")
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

    sub.add_parser("status", help="Show current ledger metadata snapshot")
    sub.add_parser("render", help="Deterministically render 08, README, TIMELINE, and 07 index")

    s_rec = sub.add_parser("reconcile", help="Zero-LLM scan of evidence/runs/**/run_manifest.json (local or --remote)")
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
    s_rev.add_argument("--approver", default="human_pi")
    s_rev.add_argument("--remote", default=None, help="Remote Streamable HTTP MCP URL, e.g. http://host:8765/mcp")
    s_rev.add_argument("--token", default=None, help="human_approver Bearer token (auto-loads from .research-lab/auth_tokens.json if omitted)")

    s_auth = sub.add_parser("auth", help="Manage role-isolated MCP authentication tokens")
    auth_sub = s_auth.add_subparsers(dest="auth_cmd", required=True)
    auth_init = auth_sub.add_parser("init", help="Generate random role tokens into gitignored .research-lab/auth_tokens.json")
    auth_init.add_argument("--overwrite", action="store_true")

    s_setup = sub.add_parser("setup-client", help="Generate verified MCP config for a target client")
    s_setup.add_argument("client", choices=list(SUPPORTED_CLIENTS))
    s_setup.add_argument("--transport", default="stdio", choices=["stdio", "http"])
    s_setup.add_argument("--url", default="http://127.0.0.1:8765/mcp")
    s_setup.add_argument("--out-dir", default=None, help="Output dir when generating Antigravity plugin bundle")

    sub.add_parser("glossary", help="Print bilingual (ZH/EN) <-> Machine Enum glossary")

    s_prop = sub.add_parser("propose", help="Submit or update a pending gated proposal by topic_key")
    s_prop.add_argument("--topic", required=True)
    s_prop.add_argument("--event-type", required=True)
    s_prop.add_argument("--title", required=True)
    s_prop.add_argument("--scope", required=True)
    s_prop.add_argument("--payload-json", required=True)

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

    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "setup-client":
        if args.client == "antigravity" and args.out_dir:
            out_path = build_antigravity_plugin_bundle(Path(args.out_dir), project_root=args.root)
            _json_out({"plugin_bundle": str(out_path)})
        else:
            _json_out(
                generate_client_config(
                    args.client,
                    project_root=args.root,
                    transport=args.transport,
                    remote_url=args.url,
                )
            )
        return 0

    if args.command == "glossary":
        print(DEFAULT_VOCAB.export_glossary_markdown())
        return 0

    if args.command == "auth":
        if args.auth_cmd == "init":
            tokens = init_auth_tokens(Path(args.root), overwrite=args.overwrite)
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
            Path(args.root),
            project_name=args.name,
            objective_summary=args.objective,
            plan_summary=args.plan,
            profile_name=args.profile,
            authority_mode=args.authority,
            lang=args.lang,
        )
        _json_out({"initialized": str(ledger.root), "meta": ledger.get_meta_snapshot()})
        return 0

    ledger = _load_ledger(args.root)

    if args.command == "status":
        _json_out(ledger.get_meta_snapshot())
    elif args.command == "render":
        written = sync_append_only_projections(ledger)
        views = render_all_readonly_views(ledger)
        _json_out({"appended": written, "views": {k: str(v) for k, v in views.items()}})
    elif args.command == "reconcile":
        remote_url = args.remote or os.environ.get("RESEARCH_LEDGER_REMOTE_URL")
        tok = None
        if remote_url:
            tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(Path(args.root))["agent"]
        _json_out(
            reconcile_workspace(
                ledger,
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
        hp = install_pre_commit_hook(ledger)
        _json_out({"installed_hook": str(hp)})
    elif args.command == "hook-pre-commit":
        return _cmd_hook_pre_commit(ledger)
    elif args.command == "review":
        if args.remote:
            tok = args.token or load_auth_tokens(Path(args.root))["human_approver"]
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
                tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(Path(args.root))["agent"]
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
                tok = args.token or os.environ.get("RESEARCH_LEDGER_TOKEN") or load_auth_tokens(Path(args.root))["agent"]
                client = RemoteMCPClient(remote_url, bearer_token=tok)
                _json_out(client.push_evidence_file(evidence_id=args.evidence_id, source_path=Path(args.path)))
            else:
                _json_out(store.push_local_evidence(evidence_id=args.evidence_id, source_path=Path(args.path)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
