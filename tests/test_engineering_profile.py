"""Engineering labels describe coverage without changing approval or research semantics."""

import json

import pytest

from research_ledger import PermissionDeniedError, ValidationError
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project, reconcile_workspace, sync_append_only_projections
from research_ledger.render import render_08_current_status, render_timeline, verify_generated_signature
from research_ledger.review import _extract_model_params


def setup_ledger(path, profile="personal-dev", lang="zh"):
    return init_project(
        path,
        project_name="Desktop",
        objective_summary="local",
        plan_summary="test",
        profile_name=profile,
        lang=lang,
    )


def batch(**extra):
    return dict(
        {
            "batch_id": "run-a",
            "plan_id": "task",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "manifest_sha256": "a" * 64,
        },
        **extra
    )


def history(ledger):
    return (ledger.root / ledger.profile.doc_by_id("05").filename).read_text("utf8")


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_dev_metadata_lifecycle(tmp_path, lang):
    ledger = setup_ledger(tmp_path, lang=lang)
    server = LedgerMCPServer(ledger, role_tokens={"reviewer": "evaluator"})
    definitions = {t["name"]: t for t in server.tool_definitions()}
    assert "record_claim" in definitions["save_discussion"]["description"]
    schema = definitions["record_batch"]["inputSchema"]["properties"]["summary"]
    assert "validation_scope" in schema["properties"]
    summary = dict(
        validation_scope=["automated", "simulated", "real_client", "automated"],
        validation_note="Windows | mock\nnot production",
        temperature=0.3,
    )
    assert _extract_model_params(summary) == {"temperature": 0.3}
    server.call_tool("record_batch", batch(summary=summary))
    first = history(ledger)
    verified = batch(verification_status="verified")
    with pytest.raises(PermissionDeniedError):
        server.call_tool("record_batch", verified)
    server.call_tool("record_batch", verified, auth_token="reviewer")
    assert history(ledger).startswith(first)
    assert sync_append_only_projections(ledger)["05"] == 0
    text = render_08_current_status(ledger)
    assert verify_generated_signature(text)[0]
    scope = "自动化、模拟环境、真实客户端" if lang == "zh" else "Automated, Simulated, Real client"
    for view in (text, history(ledger)):
        assert scope in view
        assert "Windows \\| mock not production" in view
        assert "实验批次" not in view and "Citable Claims" not in view
    assert "record_batch" in (tmp_path / "AGENTS.md").read_text("utf8")
    assert ("测试批次记录" if lang == "zh" else "Test Run Recorded") in render_timeline(ledger)
    ledger.rebuild_from_git_events()
    assert scope in render_08_current_status(ledger)
    assert sync_append_only_projections(ledger)["05"] == 0
    ledger.record_batch(**batch(manifest_sha256="b" * 64))
    assert scope not in render_08_current_status(ledger)


def test_engineering_claim_labels(tmp_path):
    ledger = setup_ledger(tmp_path)
    ledger.record_batch(**batch(verification_status="verified"), actor="evaluator")
    ledger.record_claim(
        claim_id="check",
        pool_id="desktop",
        comparison_id="mock",
        metric_name="regression",
        evidence_version="ev://run",
        batch_id="run-a",
        value_text="OK",
    )
    proposal = ledger.submit_gated_change(
        topic_key="review",
        event_type="adjudicate_claim_status",
        title="review",
        grant_scope="mock",
        payload=dict(claim_id="check", new_status="citable_restricted", boundary_note="仅限模拟服务"),
    )
    ledger.approve_proposal(
        proposal_id=proposal["proposal_id"],
        expected_content_sha256=proposal["content_sha256"],
        approver_id="owner",
        role="human_approver",
        verification_source="local_tui",
    )
    text = render_08_current_status(ledger)
    for term in ("验证对象", "测试配置", "已核准的验证结论", "限定范围内有效", "仅限模拟服务", "未标注"):
        assert term in text
    for term in ("题池", "可引用", "现行研究", "写作唯一", "实验批次"):
        assert term not in text
    assert ledger.fetch_all_state()["claims"][0]["status"] == "citable_restricted"


def test_old_history_and_manifest(tmp_path):
    ledger = setup_ledger(tmp_path)
    ledger.record_batch(**batch())
    doc = tmp_path / "03-已完成迭代与测试验证.md"
    old = doc.read_bytes() + b"\n<!-- ENTRY:batch:run-a -->\nlegacy\n"
    doc.write_bytes(old)
    sync_append_only_projections(ledger)
    assert doc.read_bytes().startswith(old)
    assert "未标注" in history(ledger)
    assert "未标注" in render_08_current_status(ledger)
    run = tmp_path / "evidence/runs/new"
    run.mkdir()
    (run / "run_manifest.json").write_text(
        json.dumps(
            batch(batch_id="new", summary={"validation_scope": ["real_device"], "validation_note": "仅本机"})
        ),
        encoding="utf8",
    )
    assert reconcile_workspace(ledger)["ingested_batches"] == ["new"]
    assert "实机" in history(ledger) and "仅本机" in render_08_current_status(ledger)
    assert not reconcile_workspace(ledger)["changed"]


@pytest.mark.parametrize(
    "invalid", [{"validation_scope": "automated"}, {"validation_scope": [1]}, {"validation_note": False}]
)
def test_reject_invalid_new_metadata(tmp_path, invalid):
    ledger = setup_ledger(tmp_path)
    seq = ledger.get_ledger_seq()
    with pytest.raises(ValidationError):
        ledger.record_batch(**batch(summary=invalid))
    assert ledger.get_ledger_seq() == seq


def test_scientific_profile_unchanged(tmp_path):
    ledger = setup_ledger(tmp_path, "academic-research")
    ledger.record_batch(**batch(summary={"validation_scope": "legacy", "validation_note": "demo"}))
    sync_append_only_projections(ledger)
    text = render_08_current_status(ledger)
    assert "正式可引用结论" in text and "实验批次运行与校验概况" in text
    assert "验证范围" not in text + history(ledger)
    assert "实验批次记录" in render_timeline(ledger)
    schema = next(t for t in LedgerMCPServer(ledger).tool_definitions() if t["name"] == "record_batch")
    assert set(schema["inputSchema"]["properties"]["summary"]["properties"]) == {"timeline_group"}


def test_engineering_glossary_is_display_only():
    from research_ledger.vocab import DEFAULT_VOCAB as vocab

    assert "validation_scope" not in vocab.enums
    assert set(vocab.display_terms["validation_scope"]) == {
        "automated", "simulated", "real_client", "real_device", "production", "manual"
    }
    assert vocab.display_terms["engineering_fields"]["unspecified"]["zh"] == "未标注"
    assert vocab.display_terms["engineering_claim"]["citable_restricted"]["zh"] == "限定范围内有效"
