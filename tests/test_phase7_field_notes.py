"""Phase 7 Automated Acceptance Tests: Field Notes (Zero-Pollution Snapshots, Custom Buckets, Isolation, SEP-1865 UI & Setup Wizard)."""

from __future__ import annotations

import json
import shutil
import subprocess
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
from research_ledger.mcp_server import MCP_APP_MIME_TYPE, MCP_APP_URI, MCP_NOTES_APP_URI, LedgerMCPServer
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
        core_srv.call_tool("note_open", {}, auth_token="tok-agent")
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

    # The permanent neutral default is independent of legacy inbox_raw.
    default_ids = [b["id"] for b in store.list_buckets()]
    assert default_ids.count("unclassified") == 1
    assert "archive_discarded" in default_ids
    with pytest.raises(ValidationError, match="不可删除"):
        store.delete_bucket(bucket_ref="archive_discarded")

    # Keep legacy buckets intact, even if empty.
    legacy_dir = tmp_path / "notes" / "inbox_raw"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((tmp_path / "notes" / "buckets.json").read_text(encoding="utf-8"))
    cfg["buckets"].insert(0, {"id": "inbox_raw", "alias": "inbox", "label": "收件箱", "system": True, "order": 0})
    (tmp_path / "notes" / "buckets.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    assert "inbox_raw" in [b["id"] for b in store.list_buckets()]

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
        ("note_open", {}),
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


def test_field_notes_standalone_mode_sep1865_ui_setup_wizard_and_cli(tmp_path: Path) -> None:
    """Verify --mode notes-only (no ledger.sqlite), SEP-1865 UI constraints, bilingual setup wizard, and `lab note` CLI."""
    # 1. Standalone MCP server without any 00~08 or ledger.sqlite
    srv = LedgerMCPServer(None, root=tmp_path, mode="notes-only")
    assert not (tmp_path / ".research-lab" / "ledger.sqlite").exists()

    tool_names = {t["name"] for t in srv.tool_definitions()}
    assert tool_names == {"note_open", "note_capture", "note_pull", "note_mark", "note_manage_buckets"}

    with pytest.raises(ValidationError, match="notes-only"):
        srv.call_tool("get_current_status", {})

    # 2. SEP-1865 MCP Apps compliance & sandbox hygiene checks
    tools_map = {t["name"]: t for t in srv.tool_definitions()}
    assert "_meta" not in tools_map["note_pull"]
    open_tool = tools_map["note_open"]
    assert open_tool["_meta"]["ui"]["resourceUri"] == MCP_NOTES_APP_URI
    entrypoints = open_tool["_meta"]["com.google.antigravity/ui"]["entrypoints"]
    assert {e["type"] for e in entrypoints} == {"aux_pane", "global"}

    # Opening the panel is distinct from explicitly retrieving recent notes.
    assert srv.call_tool("note_open", {}) == {"panel": "field-notes"}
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

    # 3. CLI `lab note`, `setup-client`, interactive `lab setup` wizard & optional Antigravity plugin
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

    skill_path = Path("skills/field-notes/SKILL.md")
    packaged = Path(__file__).resolve().parents[1] / "plugins/antigravity/research-ledger-field-notes"
    assert (fn_plugin / skill_path).read_text("utf-8") == (packaged / skill_path).read_text("utf-8")


def test_unclassified_capture_across_clients(tmp_path, monkeypatch):
    store = FieldNotesStore(tmp_path)
    store.create_bucket(label="First", alias="first", order=-30)
    store.capture_note(excerpt_verbatim="explicit", bucket="paper")
    assert store.capture_note(excerpt_verbatim="next", bucket="  ")["bucket"] == "unclassified"
    with pytest.raises(ValidationError):
        store.capture_note(excerpt_verbatim="missing bucket", bucket="invalid")
    with pytest.raises(ValidationError):
        store.capture_note(excerpt_verbatim=" ")
    with pytest.raises(ValidationError):
        store.update_bucket(bucket_ref="unclassified", label="Support")
    with pytest.raises(ValidationError):
        store.delete_bucket(bucket_ref="unclassified")

    cli = ["--root", str(tmp_path), "note"]
    assert cli_main([*cli, "add", "--text", "from CLI"]) == 0
    monkeypatch.setattr("research_ledger.cli.read_clipboard_text", lambda: "from clipboard")
    assert cli_main([*cli, "clip"]) == 0
    srv = LedgerMCPServer(None, root=tmp_path, mode="notes-only")
    cap = srv.call_tool("note_capture", {
        "excerpt_verbatim": "an excerpt",
        "user_prompts_verbatim": ["What happened?"],
    })
    assert cap["bucket"] == "unclassified"
    assert cap["human_intent_verbatim"] == ""
    saved = store.pull_notes(bucket="未分类")
    assert saved["total"] == 4
    assert all(n["intent_input_mode"] == "none" and n["integrity_ok"] for n in saved["notes"])
    assert "What happened?" in next(n["content"] for n in saved["notes"] if n["id"] == cap["id"])
    assert store.pull_notes(bucket="support")["total"] == 0


@pytest.mark.parametrize("collision", [False, True])
def test_upgrade_keeps_old_buckets_and_original_files(tmp_path, collision):
    store = FieldNotesStore(tmp_path)
    store.list_buckets()
    path = tmp_path / "notes/buckets.json"
    cfg = json.loads(path.read_text("utf-8"))
    cfg["buckets"] = [b for b in cfg["buckets"] if not b.get("default_capture")]
    (tmp_path / "notes/unclassified").rmdir()
    if collision:
        cfg["buckets"].append({"id": "unclassified", "label": "Custom", "alias": "custom"})
    path.write_text(json.dumps(cfg), encoding="utf-8")
    legacy_id = "unclassified" if collision else "01_support_evidence"
    old = tmp_path / "notes" / legacy_id / "old.md"
    old.parent.mkdir(exist_ok=True)
    old.write_bytes(b"old original")
    for _ in range(2):
        current = FieldNotesStore(tmp_path)
        defaults = [b for b in current.list_buckets() if b.get("default_capture")]
        assert len(defaults) == 1
        assert defaults[0]["id"] != legacy_id
        assert current.capture_note(excerpt_verbatim="new")["bucket"] == defaults[0]["id"]
        if collision:
            assert current.capture_note(excerpt_verbatim="explicit", bucket="custom")["bucket"] == legacy_id
    assert old.read_bytes() == b"old original"


def test_open_and_browse_never_read_bodies(tmp_path, monkeypatch):
    srv = LedgerMCPServer(None, root=tmp_path, mode="notes-only")
    srv.call_tool("note_capture", {"excerpt_verbatim": "private excerpt"})
    calls = []
    original = srv.notes._read_note_record

    def track_read(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(srv.notes, "_read_note_record", track_read)
    for name, args in [("note_open", {}), ("note_manage_buckets", {"action": "list"})]:
        result = srv.handle_jsonrpc({
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": args},
        })["result"]
        assert "private excerpt" not in json.dumps(result)
        if name == "note_open":
            assert result["structuredContent"] == {"panel": "field-notes"}
        else:
            assert sum(b["note_count"] for b in result["structuredContent"]["buckets"]) == 1
    srv.call_tool("note_capture", {"excerpt_verbatim": "second"})
    assert calls == []
    assert srv.call_tool("note_pull", {"bucket": "unclassified"})["total"] == 2
    assert len(calls) == 2
    assert srv.call_tool("note_pull", {"query": "private excerpt"})["total"] == 1


@pytest.mark.parametrize("uri", [MCP_APP_URI, MCP_NOTES_APP_URI])
def test_embedded_panel_protocol_and_navigation(tmp_path, uri):
    ledger = init_project(tmp_path, project_name="Panels", objective_summary="Check UI", plan_summary="Demo")
    srv = LedgerMCPServer(ledger, mode="full")
    html = srv.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri}
    })["result"]["contents"][0]["text"]
    assert 'const uiVersion = "2026-01-26"' in html
    assert "protocolVersion: uiVersion" in html and "hostCapabilities" in html
    if not shutil.which("node"):
        pytest.skip("Node.js is optional for the embedded JavaScript smoke test")
    subprocess.run(
        ["node", str(Path(__file__).with_name("panel_host.cjs"))],
        input=json.dumps({"html": html, "notes": uri == MCP_NOTES_APP_URI}),
        text=True, encoding="utf-8", check=True, timeout=15,
    )
