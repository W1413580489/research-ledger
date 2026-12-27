"""Public Agent operations must agree across CLI, MCP and rendered views."""

import hashlib
import json
from pathlib import Path

import pytest

from research_ledger import LedgerUnboundError, PermissionDeniedError, PrerequisiteError, ValidationError
from research_ledger.cli import main
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project


@pytest.fixture
def archive(tmp_path):
    return init_project(tmp_path / "档案", project_name="pilot", objective_summary="test", plan_summary="pilot")


def test_plan_api_retry_restore_and_fork(archive):
    server = LedgerMCPServer(archive, mode="full", with_review=True)
    data = {"plan_id": "a", "title": "初稿", "is_exploratory": True, "thresholds": {"x": {"min": 1}}}
    assert server.call_tool("get_plan", {"plan_id": "a"}) == {"plan": None}
    first = server.call_tool("draft_plan", data)
    assert server.call_tool("draft_plan", data)["deduplicated"]
    server.call_tool("draft_plan", {**data, "title": "第二版"})
    assert server.call_tool("draft_plan", data)["ledger_seq"] == first["ledger_seq"] + 2
    plan = server.call_tool("get_plan", {"plan_id": "a"})["plan"]
    assert all(plan[k] == v for k, v in data.items())
    child = {**data, "plan_id": "b", "derived_from": "a"}
    server.call_tool("draft_plan", child)
    server.call_tool("draft_plan", {**data, "plan_id": "b", "notes": "new"})
    assert archive.get_plan("b")["derived_from"] == "a"
    assert {p["plan_id"] for p in server.call_tool("review_roadmap")["unlinked"]["plans"]} == {"a", "b"}
    archive.abandon_plan(plan_id="b", reason="finished")
    with pytest.raises(PrerequisiteError):
        server.call_tool("draft_plan", child)


def test_plan_guards(archive, tmp_path):
    server = LedgerMCPServer(archive, role_tokens={"blind": "blind_reviewer"})
    data = {"plan_id": "a", "title": "draft"}
    seq = archive.get_ledger_seq()
    for params in ({"actor": "human_approver"}, {"title": " "}, {"derived_from": "a"},
                   {"derived_from": "missing"}, {"is_exploratory": "false"}, {"thresholds": []}):
        with pytest.raises(ValidationError):
            server.call_tool("draft_plan", {**data, **params})
    for tool in ("get_plan", "draft_plan"):
        with pytest.raises(PermissionDeniedError):
            server.call_tool(tool, data, auth_token="blind")
    with pytest.raises(PermissionDeniedError):
        LedgerMCPServer(archive, mode="review-only").call_tool("draft_plan", data)
    with pytest.raises(LedgerUnboundError):
        LedgerMCPServer(binding_mode="explicit", bindings_dir=tmp_path / "settings").call_tool("draft_plan", data)
    assert seq == archive.get_ledger_seq()


def test_cli_cross_transport(archive, tmp_path, capsys):
    target = ["--root", str(archive.root), "--expect-project", archive.get_meta_snapshot()["project_uuid"]]
    def call(*command, data=None, code=0):
        path = tmp_path / "请求.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8-sig")
        args = ["--input", str(path)] if data is not None else []
        assert main([*target, *command, *args]) == code
        return json.loads(capsys.readouterr().out)
    server = LedgerMCPServer(archive, mode="full", with_review=True)
    for cmd in ["draft-plan", "record-batch", "record-claim"]:
        assert call(cmd, "--schema")["name"] == cmd.replace("-", "_")
    assert call("draft-plan", data={"title": "A", "plan_id": "a", "is_exploratory": True})["ack"]
    assert server.call_tool("get_plan", {"plan_id": "a"})["plan"]["status"] == "draft"
    batch = dict(batch_id="b", plan_id="a", verification_status="pending_verify", execution_status="finished")
    batch["manifest_sha256"] = hashlib.sha256(json.dumps(batch).encode()).hexdigest()
    assert call("record-batch", data={**batch, "verification_status": "verified"}, code=1)["error"] == "PermissionDeniedError"
    assert not archive.fetch_all_state()["batches"]
    assert call("record-batch", data=batch)["ack"]
    assert call("record-batch", data=batch)["deduplicated"]
    claim = dict(batch_id="b", metric_name="exact", pool_id="s1", comparison_id="c1",
                 evidence_version="v1", numeric_value=1, value_text="1")
    assert call("record-claim", data=claim)["claim_id"]
    assert archive.fetch_all_state()["claims"][0]["status"] == "unapproved"
    assert call("call", "review_experiments")["total_runs"] == 1
    assert call("call", "review_timeline")["timeline_nodes"][-1]["title"] == "b"
    assert call("call", "get_current_status")["ledger_seq"] == archive.get_ledger_seq()
    assert call("call", "get_plan", data={"plan_id": "a", "auth_token": "bad"}, code=1)["error"]
    assert "b" in (archive.root / "TIMELINE.md").read_text("utf8")


def test_bundled_skill_examples_and_references(tmp_path):
    import re
    from research_ledger.adapters import bundle_skill

    for skill in ("research-ledger", "research-review", "field-notes"):
        bundle_skill(tmp_path, skill)
        target = tmp_path / "skills" / skill
        packaged = Path(__file__).parents[1] / "plugins" / "antigravity"
        folder = {"research-ledger": "research-ledger", "research-review": "research-ledger-review",
                  "field-notes": "research-ledger-field-notes"}[skill]
        for path in target.rglob("*.md"):
            assert path.read_text("utf8") == (packaged / folder / "skills" / skill / path.relative_to(target)).read_text("utf8")
    root = tmp_path / "skills" / "research-ledger"
    refs = re.findall(r"\]\((references/[^)]+)\)", (root / "SKILL.md").read_text("utf8"))
    assert len(set(refs)) == 5 and all((root / f).is_file() for f in refs)
    examples = (root / "references/examples.md").read_text("utf8")
    draft, manifest, metric, proposal = [json.loads(raw) for raw in re.findall(r'```json\n(.*?)\n```', examples, re.S)]
    archive = init_project(tmp_path / "example", project_name="example", objective_summary="test", plan_summary="pilot")
    server = LedgerMCPServer(archive, mode="full", with_review=True)
    assert server.call_tool("draft_plan", draft)["ack"]
    run = archive.root / "evidence" / "runs" / manifest["batch_id"]
    run.mkdir(parents=True)
    (run / "scores.csv").write_text("correct\n8\n", encoding="utf8")
    (run / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    assert main(["--root", str(archive.root), "reconcile"]) == 0
    assert server.call_tool("record_claim", metric)["claim_id"]
    assert server.call_tool("propose_gated_change", proposal)["mode"] == "proposal_created"
    assert server.call_tool("list_pending_proposals")["proposals"][0]["status"] == "pending"
    assert len(server.call_tool("list_evidence")["items"]) == 1
    assert archive.get_plan(draft["plan_id"])["status"] == "draft"


def test_unreadable_database_does_not_change_identity(archive, tmp_path, monkeypatch):
    import sqlite3
    from research_ledger.bindings import inspect_ledger_dir, resolve_cli_workspace_ledger, UserBindingStore

    original = archive.get_meta_snapshot()["project_uuid"]
    def refused(*args, **kwargs):
        raise sqlite3.OperationalError("unavailable")
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", refused)
        info = inspect_ledger_dir(archive.root)
        assert not info["usable"] and not info["ledger_id"] and info["identity_error"]
        with pytest.raises(PermissionDeniedError, match="无法读取研究档案身份证"):
            resolve_cli_workspace_ledger(archive.root, explicit_root=True, expect_project=original)
        with pytest.raises(PermissionDeniedError):
            UserBindingStore(config_dir=tmp_path / "settings").register_ledger(archive.root)
    assert inspect_ledger_dir(archive.root)["ledger_id"] == original


def test_codex_and_antigravity_full_bundle_parity(tmp_path, monkeypatch):
    import runpy
    import tomllib
    from research_ledger.adapters import build_antigravity_plugin_bundle

    repo = Path(__file__).resolve().parents[1]
    version = tomllib.loads((repo / "pyproject.toml").read_text("utf8"))["project"]["version"]
    builder = runpy.run_path(str(repo / "plugins/codex/build_local.py"))["build"]
    monkeypatch.setattr("shutil.which", lambda name: str(tmp_path / name))
    builder(tmp_path / "market", lang="zh", mode="full")
    codex = tmp_path / "market/plugins/research-ledger"
    ag = build_antigravity_plugin_bundle(tmp_path / "ag", mode="full", with_review=True, multi_project=True)
    manifests = [codex / ".codex-plugin/plugin.json", ag / "plugin.json",
                 *(repo / "plugins/antigravity").glob("*/plugin.json")]
    assert len(manifests) == 5
    from research_ledger.versions import VERSION, PLUGIN_VERSION
    assert version == VERSION and PLUGIN_VERSION == version.replace(".dev", "-dev.")
    assert all(json.loads(path.read_text("utf8"))["version"] == PLUGIN_VERSION for path in manifests)

    def skills(folder):
        return {p.relative_to(folder): p.read_bytes() for p in (folder / "skills").rglob("*.md")}

    assert len(skills(ag)) == 8 and skills(ag) == skills(codex)
    for cfg in (codex / ".mcp.json", ag / "mcp_config.json"):
        server, = json.loads(cfg.read_text("utf8"))["mcpServers"].values()
        args = server["args"]
        assert "--multi-project" in args and "--with-review" in args and "--root" not in args
        for flag, value in (("--transport", "stdio"), ("--mode", "full"), ("--lang", "zh")):
            assert args[args.index(flag) + 1] == value


@pytest.mark.parametrize("dataset,protocol,metric,code", [
    ("d", "p", "accuracy", 0), ("d", "p", None, 0), ("d2", "p", None, 2),
    ("d", "p2", None, 2), ("d", "p", "unexpected", 2), ("d", None, None, 3),
])
def test_lint_declarations(archive, capsys, dataset, protocol, metric, code):
    archive.upsert_draft_plan(plan_id="demo", title="Demo", dataset_ref="d",
                              protocol_ref="p", thresholds={"accuracy": {"min": 0.5}})
    before = archive.fetch_all_state()
    args = ["--root", str(archive.root), "lint", "--plan-id", "demo", "--dataset-ref", dataset]
    if protocol:
        args += ["--protocol-ref", protocol]
    if metric:
        args += ["--metric-name", metric]
    capsys.readouterr()
    assert main(args) == code
    report = json.loads(capsys.readouterr().out)
    assert report["scope"] == "declared_inputs_only" and report["plan_status"] == "draft"
    assert report["ledger_seq"] == before["meta"]["ledger_seq"] and report["checked_at"]
    assert report["checks"]["metric_name"]["status"] == (
        "not_applicable" if metric is None else "pass" if metric == "accuracy" else "fail")
    assert report["checks"]["protocol_ref"]["status"] == (
        "unknown" if protocol is None else "pass" if protocol == "p" else "fail")
    assert archive.fetch_all_state() == before
    if metric is None:
        result = archive.record_batch(batch_id="sample", plan_id="demo", manifest_sha256="a" * 64,
                                      execution_status="finished", verification_status="pending_verify",
                                      dataset_ref=dataset, protocol_ref=protocol)
        assert result.get("drift_flags", []) == report["drift_flags"]


def test_lint_exploration_and_unknown(archive, capsys):
    target = ["--root", str(archive.root), "lint", "--plan-id", "demo", "--dataset-ref", "new"]
    assert main(target) == 3
    assert archive.get_plan("demo") is None
    archive.upsert_draft_plan(plan_id="demo", title="Demo", dataset_ref="old", is_exploratory=True)
    capsys.readouterr()
    assert main(target) == 2
    assert json.loads(capsys.readouterr().out)["exploratory"] is True
    result = archive.record_batch(batch_id="pilot", plan_id="demo", dataset_ref="new",
                                  execution_status="finished", verification_status="pending_verify",
                                  manifest_sha256="b" * 64)
    assert "drift_flags" not in result
