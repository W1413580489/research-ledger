"""Phase 7 Automated Acceptance Tests: Field Notes (Zero-Pollution Snapshots, Custom Buckets, Isolation, SEP-1865 UI & Local CSRF)."""

from __future__ import annotations

import json
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from research_ledger import (
    EvidenceSecurityError,
    FieldNotesStore,
    PermissionDeniedError,
    ValidationError,
)
from research_ledger.adapters import build_antigravity_field_notes_plugin_bundle, generate_client_config
from research_ledger.cli import main as cli_main, run_setup_wizard
from research_ledger.exporter import export_review_pack
from research_ledger.mcp_server import MCP_APP_MIME_TYPE, MCP_NOTES_APP_URI, LedgerMCPServer
from research_ledger.notes import build_local_notes_ui_server
from research_ledger.project import init_project


def _git(cwd: Path, *args: str) -> None:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"


def test_field_notes_auto_snapshot_and_anti_pollution_rejection(tmp_path: Path) -> None:
    """Capturing a note auto-binds ledger_seq/plan/batch/Git snapshot and mechanically rejects AI summary fields."""
    _git(tmp_path, "init", "-b", "main")
    _git(tmp_path, "config", "user.email", "tester@example.com")
    _git(tmp_path, "config", "user.name", "Tester")
    _git(tmp_path, "config", "commit.gpgsign", "false")

    ledger = init_project(
        tmp_path,
        project_name="Field Notes Study",
        objective_summary="Verify zero-pollution sidecar capture",
        plan_summary="Stage 1 baseline -> Stage 2 ablation",
        authority_mode="git_main_authority",
    )
    ledger.record_batch(
        batch_id="batch-fn-01",
        plan_id="plan-fn",
        execution_status="finished",
        verification_status="verified",
        manifest_sha256="abcdef0123456789",
    )
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-m", "initial commit")

    # Default server mode is `core` (Field Notes opt-in extension is disabled unless explicitly enabled)
    core_srv = LedgerMCPServer(ledger, role_tokens={"tok-agent": "agent"}, default_role="agent")
    assert not any(t["name"].startswith("note_") for t in core_srv.tool_definitions())
    core_resources = core_srv.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "resources/list"})["result"]["resources"]
    assert all(r["uri"] != MCP_NOTES_APP_URI for r in core_resources)
    with pytest.raises(ValidationError, match="Field Notes 扩展未启用"):
        core_srv.call_tool("note_pull", {}, auth_token="tok-agent")

    srv = LedgerMCPServer(ledger, mode="full", role_tokens={"tok-agent": "agent"}, default_role="agent")

    # Forbidden AI summary/analysis fields MUST be hard-rejected
    for bad_key in ("summary", "ai_summary", "interpretation", "analysis", "tags"):
        with pytest.raises(ValidationError, match="防污染拦截"):
            srv.call_tool(
                "note_capture",
                {
                    "excerpt_verbatim": "Candidate pool coverage explains most of the ceiling.",
                    bad_key: "AI guessed this belongs to Discussion",
                },
                auth_token="tok-agent",
            )

    # Valid verbatim capture records ledger_seq, batch, Git branch & persists last_source_tool
    cap = srv.call_tool(
        "note_capture",
        {
            "excerpt_verbatim": "Deviation rate 69% shows models overestimate unsupported edits.",
            "bucket": "counter",
            "human_intent_verbatim": "Good defense against closed-pool critique",
            "user_prompts_verbatim": ["Is the closed pool unfairly constraining models?"],
            "source_tool": "DeepSeek",
        },
        auth_token="tok-agent",
    )
    assert cap["bucket"] == "02_counter_and_risk"
    assert cap["ledger_seq"] == ledger.get_ledger_seq()
    assert cap["git_branch"] == "main"
    assert cap["source_tool"] == "DeepSeek"
    assert (tmp_path / cap["rel_path"]).exists()

    # Server remembers last_source_tool in buckets.json (without browser localStorage)
    bkt_res = srv.call_tool("note_manage_buckets", {"action": "list"}, auth_token="tok-agent")
    assert bkt_res["last_source_tool"] == "DeepSeek"


def test_field_notes_immutable_body_lock_and_speculation_isolation(tmp_path: Path) -> None:
    """Section 3 speculation is stripped by default; tampering with Sections 1-2 breaks immutable_sha256 lock."""
    store = FieldNotesStore(tmp_path)
    cap = store.capture_note(
        excerpt_verbatim="Raw observation from model run B.",
        bucket="paper",
        human_intent_verbatim="Use in Limitations",
        source_tool="Claude",
    )
    note_file = tmp_path / cap["rel_path"]

    # Appending to Section 3 (AI speculation zone) does not violate immutable Sections 1-2
    note_file.write_text(
        note_file.read_text(encoding="utf-8") + "- Speculative AI idea: maybe cite X\n",
        encoding="utf-8",
    )
    pulled_default = store.pull_notes(bucket="paper")
    assert pulled_default["returned"] == 1
    assert "Speculative AI idea" not in pulled_default["notes"][0]["content"]
    assert pulled_default["notes"][0]["integrity_ok"] is True

    pulled_with_ai = store.pull_notes(bucket="paper", include_ai_speculation=True)
    assert "Speculative AI idea" in pulled_with_ai["notes"][0]["content"]

    # Frontmatter-only mark_note succeeds and preserves integrity
    marked = store.mark_note(
        note_id=cap["id"],
        bucket="support",
        status="linked",
        add_nodes=["P-Limitation"],
    )
    assert marked["bucket"] == "01_support_evidence"
    assert marked["status"] == "linked"
    assert marked["linked_nodes"] == ["P-Limitation"]
    assert marked["integrity_ok"] is True
    assert not note_file.exists()  # moved physically to 01_support_evidence

    # Tampering with immutable Sections 1-2 MUST be caught by SHA-256 lock
    moved_file = tmp_path / marked["rel_path"]
    tampered_text = moved_file.read_text(encoding="utf-8").replace("Raw observation", "Altered observation")
    moved_file.write_text(tampered_text, encoding="utf-8")
    with pytest.raises(EvidenceSecurityError, match="SHA-256 校验失败"):
        store.mark_note(note_id=cap["id"], status="consumed")


def test_field_notes_custom_buckets_crud_and_safe_delete_to_archive(tmp_path: Path) -> None:
    """Users can create, rename/edit, and safely delete custom buckets; deleted bucket notes migrate to archive_discarded."""
    store = FieldNotesStore(tmp_path)

    # Default buckets do NOT include inbox_raw; archive_discarded is protected from deletion
    default_ids = [b["id"] for b in store.list_buckets()]
    assert "inbox_raw" not in default_ids
    assert "archive_discarded" in default_ids
    with pytest.raises(ValidationError, match="不可删除"):
        store.delete_bucket(bucket_ref="archive_discarded")

    # Legacy empty inbox_raw in an existing buckets.json is automatically cleaned up
    legacy_dir = tmp_path / "notes" / "inbox_raw"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((tmp_path / "notes" / "buckets.json").read_text(encoding="utf-8"))
    cfg["buckets"].insert(0, {"id": "inbox_raw", "alias": "inbox", "label": "收件箱", "system": True, "order": 0})
    (tmp_path / "notes" / "buckets.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    assert "inbox_raw" not in [b["id"] for b in store.list_buckets()]

    # Create a custom bucket & capture a note into it by Chinese label
    created = store.create_bucket(
        label="审稿人回复",
        alias="rebuttal",
        description="针对审稿人常见质疑的回应弹药",
    )
    assert created["id"] == "rebuttal"
    assert (tmp_path / "notes" / "rebuttal").is_dir()

    cap = store.capture_note(
        excerpt_verbatim="Table 2 already ablates step budget from 2 to 8.",
        bucket="审稿人回复",
        source_tool="Gemini",
    )
    assert cap["bucket"] == "rebuttal"

    # Rename/edit bucket (including physical directory ID rename) -> note migrates cleanly
    updated = store.update_bucket(
        bucket_ref="rebuttal",
        label="审稿人答辩弹药",
        alias="rebut",
        new_id="reviewer_rebuttal",
    )
    assert updated["id"] == "reviewer_rebuttal"
    assert updated["note_count"] == 1
    assert (tmp_path / "notes" / "reviewer_rebuttal" / f"{cap['id']}.md").exists()

    # Delete non-empty custom bucket -> notes MUST safely migrate into archive_discarded by default!
    deleted = store.delete_bucket(bucket_ref="reviewer_rebuttal")
    assert deleted["deleted_bucket"] == "reviewer_rebuttal"
    assert deleted["moved_notes_count"] == 1
    assert deleted["moved_to_bucket"] == "archive_discarded"
    archived_file = tmp_path / "notes" / "archive_discarded" / f"{cap['id']}.md"
    assert archived_file.exists()

    archived_pull = store.pull_notes(bucket="archive_discarded", include_archived=True)
    assert archived_pull["returned"] == 1
    assert archived_pull["notes"][0]["status"] == "archived"
    assert archived_pull["notes"][0]["integrity_ok"] is True


def test_field_notes_security_isolation_export_exclusion_and_promote(tmp_path: Path) -> None:
    """blind_reviewer gets 403; notes/ never leaks into formal exports; mature notes promote cleanly into ledger."""
    ledger = init_project(
        tmp_path,
        project_name="Isolation Check",
        objective_summary="Verify notes isolation from blind_reviewer and formal exports",
        plan_summary="Plan",
        authority_mode="mcp_server_authority",
    )
    srv = LedgerMCPServer(
        ledger,
        mode="full",
        role_tokens={"tok-agent": "agent", "tok-blind": "blind_reviewer"},
        default_role="agent",
    )

    cap = srv.call_tool(
        "note_capture",
        {
            "excerpt_verbatim": "Try running an out-of-pool proposal probe before camera-ready.",
            "bucket": "reserve",
            "human_intent_verbatim": "Conditional probe if time permits",
            "trigger_condition": "IF reviewer asks about pool fairness THEN run probe",
            "source_tool": "Claude",
        },
        auth_token="tok-agent",
    )

    # blind_reviewer is blocked (403) from ALL note_* tools
    for tool_name, targs in (
        ("note_capture", {"excerpt_verbatim": "x"}),
        ("note_pull", {}),
        ("note_mark", {"note_id": cap["id"], "status": "consumed"}),
        ("note_manage_buckets", {"action": "list"}),
    ):
        with pytest.raises(PermissionDeniedError):
            srv.call_tool(tool_name, targs, auth_token="tok-blind")

    # Formal review pack export MUST NEVER include any file from notes/
    pack_dir = tmp_path / "formal_pack"
    export_review_pack(ledger, pack_dir, mode="formal")
    manifest = json.loads((pack_dir / "REVIEW_PACK_MANIFEST.json").read_text(encoding="utf-8"))
    assert not any(p.startswith("notes/") for p in manifest["files"])
    assert not (pack_dir / "notes").exists()

    # Promote mature note into a formal 04 draft plan -> marks note consumed & records promoted_to
    prom = srv.call_tool(
        "note_promote",
        {
            "note_id": cap["id"],
            "target": "draft_plan",
            "title": "Out-of-Pool Proposal Probe (Draft)",
            "plan_id": "plan-probe-01",
        },
        auth_token="tok-agent",
    )
    assert prom["promoted_ref"] == "draft_plan:plan-probe-01"
    assert prom["note"]["status"] == "consumed"
    assert any(p["plan_id"] == "plan-probe-01" for p in ledger.fetch_all_state()["plans"])


def test_field_notes_standalone_mode_sep1865_ui_local_csrf_and_cli(tmp_path: Path) -> None:
    """Verify --mode notes-only (no ledger.sqlite), SEP-1865 UI constraints, localhost CSRF, and `lab note` CLI."""
    # 1. Standalone MCP server without any 00~08 or ledger.sqlite
    srv = LedgerMCPServer(None, root=tmp_path, mode="notes-only")
    assert not (tmp_path / ".research-lab" / "ledger.sqlite").exists()

    tool_names = {t["name"] for t in srv.tool_definitions()}
    assert tool_names == {"note_capture", "note_pull", "note_mark", "note_manage_buckets"}

    with pytest.raises(ValidationError, match="notes-only"):
        srv.call_tool("get_current_status", {})

    # 2. SEP-1865 MCP Apps compliance & sandbox hygiene checks
    tools_map = {t["name"]: t for t in srv.tool_definitions()}
    pull_tool = tools_map["note_pull"]
    assert pull_tool["_meta"]["ui"]["resourceUri"] == MCP_NOTES_APP_URI
    entrypoints = pull_tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]
    assert {e["type"] for e in entrypoints} == {"aux_pane", "global"}

    # Entrypoint launches invoke note_pull with {}
    empty_pull = srv.call_tool("note_pull", {})
    assert "buckets" in empty_pull and "notes" in empty_pull

    res_read = srv.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}}
    )
    html = res_read["result"]["contents"][0]["text"]
    assert res_read["result"]["contents"][0]["mimeType"] == MCP_APP_MIME_TYPE
    assert "DeepSeek" in html
    assert "Ctrl+V 或直接粘贴" in html
    assert "这句话的用处" in html
    assert "bucketCardsGrid" in html
    assert "deleteModal" in html
    assert "parseNoteForDisplay" in html
    assert "@media (min-width: 1100px)" in html
    assert 'editBtn.className = "btn-sm btn-accent"' in html
    assert 'archBtn.className = "btn-sm btn-danger"' in html
    assert "已采用" not in html
    assert "收件箱" not in html
    assert "<form" not in html.lower()
    assert "window.prompt" not in html and "window.confirm" not in html
    assert "localStorage" not in html

    # English UI mode (--lang en)
    srv_en = LedgerMCPServer(None, root=tmp_path, mode="notes-only", lang="en")
    html_en = srv_en.handle_jsonrpc(
        {"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": MCP_NOTES_APP_URI}}
    )["result"]["contents"][0]["text"]
    assert 'const UI_LANG = "en"' in html_en
    assert "Ctrl+V or paste here" in html_en
    assert "Why this matters" in html_en

    # 3. Localhost `lab note ui` server enforces 127.0.0.1, per-launch CSRF token, and Origin check
    store = FieldNotesStore(tmp_path)
    httpd, csrf_token = build_local_notes_ui_server(store, port=0)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    try:
        with urllib.request.urlopen(base + "/", timeout=5) as resp:
            assert resp.status == 200
            served_html = resp.read().decode("utf-8")
            assert csrf_token in served_html

        # Missing CSRF token -> 401
        req_no_tok = urllib.request.Request(
            base + "/api/rpc",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "note_pull", "arguments": {}}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_401:
            urllib.request.urlopen(req_no_tok, timeout=5)
        assert exc_401.value.code == 401

        # Cross-origin CSRF attempt -> 403
        req_evil = urllib.request.Request(
            base + "/api/rpc",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "X-FieldNotes-Token": csrf_token,
                "Origin": "http://evil.example",
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_403:
            urllib.request.urlopen(req_evil, timeout=5)
        assert exc_403.value.code == 403

        # Valid loopback request with CSRF token -> 200 and captures note
        req_ok = urllib.request.Request(
            base + "/api/rpc",
            data=json.dumps({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "note_capture",
                    "arguments": {
                        "excerpt_verbatim": "Saved via loopback UI",
                        "bucket": "paper",
                        "source_tool": "DeepSeek",
                    },
                },
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-FieldNotes-Token": csrf_token},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["result"]["structuredContent"]["bucket"] == "03_paper_material"
    finally:
        httpd.shutdown()
        httpd.server_close()

    # 4. CLI `lab note`, `setup-client`, interactive `lab setup` wizard & optional Antigravity plugin
    assert cli_main(["--root", str(tmp_path), "note", "add", "--text", "CLI note excerpt", "-b", "support", "-s", "GPT"]) == 0
    assert cli_main(["--root", str(tmp_path), "note", "bucket", "add", "--label", "实验灵感", "--alias", "ideas"]) == 0
    assert cli_main(["--root", str(tmp_path), "note", "bucket", "delete", "ideas"]) == 0

    cfg_core = generate_client_config("codex", project_root="./my-study", transport="stdio")
    assert '"--mode", "core"' in cfg_core["content"] and '"--lang", "zh"' in cfg_core["content"]

    cfg_notes = generate_client_config("codex", project_root="./my-notes", transport="stdio", mode="notes-only", lang="en")
    assert '"--mode", "notes-only"' in cfg_notes["content"] and '"--lang", "en"' in cfg_notes["content"]
    assert "disabled_tools" not in cfg_notes["content"]

    # Interactive setup wizard selects English + Field Notes opt-in + Claude Code + stdio
    answers = iter(["2", "2", "claude-code", "1"])
    wiz_res = run_setup_wizard(
        project_root="./demo-study",
        input_fn=lambda _p: next(answers),
        output_fn=lambda _m: None,
    )
    assert wiz_res["lang"] == "en"
    assert wiz_res["mode"] == "full"
    assert wiz_res["with_notes"] is True
    assert wiz_res["client"] == "claude-code"
    wiz_args = json.loads(wiz_res["config"]["content"])["mcpServers"]["research-ledger"]["args"]
    assert "--mode" in wiz_args and "full" in wiz_args
    assert "--lang" in wiz_args and "en" in wiz_args

    assert cli_main(["--root", str(tmp_path), "setup", "--non-interactive", "--lang", "en", "--with-notes", "--client", "cursor"]) == 0

    # Optional Antigravity Field Notes plugin bundle complies with strict plugin.json schema
    fn_plugin = build_antigravity_field_notes_plugin_bundle(tmp_path / "ag-fn-plugin", project_root=".", lang="en")
    fn_manifest = json.loads((fn_plugin / "plugin.json").read_text(encoding="utf-8"))
    assert fn_manifest["name"] == "research-ledger-field-notes"
    assert len(fn_manifest["suggestedPrompts"]) == 3
    fn_mcp = json.loads((fn_plugin / "mcp_config.json").read_text(encoding="utf-8"))
    assert "--mode" in fn_mcp["mcpServers"]["research-ledger-field-notes"]["args"]
    assert "notes-only" in fn_mcp["mcpServers"]["research-ledger-field-notes"]["args"]
    assert "en" in fn_mcp["mcpServers"]["research-ledger-field-notes"]["args"]
