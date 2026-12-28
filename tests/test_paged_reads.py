import json

import pytest

from research_ledger.errors import ValidationError
from research_ledger.evidence_store import EvidenceStore
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project, reconcile_workspace
from research_ledger.render import verify_generated_signature


def setup_archive(root, profile="academic-research", lang="zh"):
    ledger = init_project(root, project_name="Demo", plan_summary="Plan", objective_summary="Test",
                          profile_name=profile, lang=lang)
    return ledger, LedgerMCPServer(ledger, role_tokens={"blind": "blind_reviewer"})


@pytest.mark.parametrize("profile", ["personal-dev", "academic-research"])
@pytest.mark.parametrize("lang", ["en", "zh"])
def test_window(tmp_path, profile, lang):
    ledger, server = setup_archive(tmp_path, profile, lang)
    ledger.save_discussion(topic_key="demo", title="Test", summary="private-detail")
    for i, status in enumerate(["failed_tech", "interrupted", "running"] + ["finished"] * 4):
        ledger.record_batch(batch_id=f"run-{i}", plan_id=f"p{i % 2}", manifest_sha256=str(i)*64,
                            execution_status=status, summary={"drift_flags": ["test"] if i == 3 else []},
                            verification_status="verify_failed" if i == 4 else "pending_verify")

    def page(**args):
        result = server.call_tool("get_current_status", {"view": "window", "limit": 2, **args}, auth_token="blind")
        assert "private-detail" not in str(result)
        assert verify_generated_signature(result["markdown_08"])[0]
        return result["batch_page"], result["markdown_08"]

    info, text = page()
    assert info["global_attention"] == 5 and info["global_pending_verify"] == 6
    assert "run-6" in text and "run-0" not in text and info["next_offset"] == 2
    info, text = page(attention_only=True, plan_id="p0", offset=2)
    assert info["total"] == 3 and info["next_offset"] is None and "run-0" in text
    assert page(plan_id="missing")[0]["total"] == 0
    for kwargs in ({"offset": -1}, {"limit": 101}, {"limit": True}, {"attention_only": 1}):
        with pytest.raises(ValidationError):
            page(**kwargs)


def test_evidence_visibility(tmp_path):
    ledger, server = setup_archive(tmp_path)
    store = EvidenceStore(ledger)
    for i, visibility in enumerate(["holdout_isolated", "public", "blind_restricted"]):
        f = tmp_path / f"item{i}.txt"
        f.write_text(str(i))
        store.register_file(source_path=f, evidence_id=f"e{i}", visibility=visibility)

    def read(**kwargs):
        return server.call_tool("list_evidence", kwargs, auth_token="blind")

    original = read()["items"]
    assert len(original) == 2
    for offset in (0, 1):
        result = read(view="summary", offset=offset, limit=1)
        assert result["page"]["total"] == 2
        item, = result["items"]
        assert item["sha256"] == original[offset]["sha256"] and "summary" not in item
        assert read(evidence_id=item["evidence_id"])["items"] == [original[offset]]
    assert read(evidence_id="e0") == read(evidence_id="missing")
    with pytest.raises(ValidationError):
        read(limit=0)


def test_summary_receipt(tmp_path):
    ledger, server = setup_archive(tmp_path)
    folder = tmp_path / "evidence/runs/demo"
    folder.mkdir(parents=True)
    artifacts = []
    for i in range(5):
        f = folder / f"{i}.txt"
        f.write_text(str(i))
        artifacts.append(dict(path=f.name, evidence_id=f"e{i}", visibility="public"))
    (folder / "run_manifest.json").write_text(json.dumps(dict(
        batch_id="demo", plan_id="p", execution_status="finished",
        verification_status="pending_verify", artifacts=artifacts)))
    result = reconcile_workspace(ledger, capture_env=False, summary=True)
    assert result["uploaded_evidence_count"] == 5 and len(result["uploaded_evidence_sample"]) == 3
    assert len(server.call_tool("list_evidence")["items"]) == 5
    assert not reconcile_workspace(ledger, capture_env=False, summary=True)["changed"]

