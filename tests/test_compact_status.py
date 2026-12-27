import json

import pytest

from research_ledger import ValidationError
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.render import render_all_readonly_views, render_progress_snapshot, verify_generated_signature


@pytest.mark.parametrize("profile", ["academic-research", "personal-dev"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_compact(tmp_path, profile, lang):
    ledger = init_project(tmp_path / "archive", project_name="Test", objective_summary="Objective",
                          plan_summary="Plan", profile_name=profile, lang=lang)
    server = LedgerMCPServer(ledger, role_tokens={"b": "blind_reviewer"})
    def status(view="compact", token=None):
        return server.call_tool("get_current_status", {"view": view}, auth_token=token)

    with pytest.raises(ValidationError):
        status("unknown")
    assert status() == status("full")
    ledger.save_discussion(topic_key="test", title="Topic", summary="Sensitive discussion")
    for i in range(34):
        summary = {"validation_scope": ["automated"], "validation_note": "Offline only"}
        if i == 33:
            summary["drift_flags"] = ["config"]
        ledger.record_batch(batch_id=f"run-{i:03}", plan_id="plan", summary=summary,
                            execution_status={30: "failed_tech", 31: "interrupted"}.get(i, "finished"),
                            verification_status="verify_failed" if i == 32 else
                            ("verified" if i < 15 else "pending_verify"),
                            manifest_sha256=f"{i:064x}"[::-1])
        if i == 2:
            assert status() == status("full")
        if i == 14:
            assert "× 15" in status()["markdown_08"]
            assert "No recorded batches" not in status()["markdown_08"]
    render_all_readonly_views(ledger)
    full, compact = status("full"), status()
    assert full == server.call_tool("get_current_status")
    assert full["markdown_08"] == (ledger.root / ledger.profile.doc_by_id("08").filename).read_text("utf8")
    md = compact["markdown_08"]
    assert dict(compact, markdown_08=full["markdown_08"]) == full
    assert verify_generated_signature(md)[0] and md.count("× 15") == 2
    assert "view=full" in md and "Sensitive discussion" not in str(status(token="b"))
    for i in range(34):
        assert md.count(f"run-{i:03}") == 1 and f"{i:064x}"[::-1][:12] in md
        if i >= 30:
            row = next(line for line in full["markdown_08"].splitlines() if f"run-{i:03}" in line)
            assert row in md
    sizes = [len(json.dumps(v, ensure_ascii=False).encode()) for v in (full, compact)]
    print(profile, lang, "JSON bytes full compact", *sizes)
    assert sizes[1] < sizes[0]

    # Inject renderer fixtures only. No approval events or credentials.
    state = ledger.fetch_progress_state()
    claim = dict(pool_id="pool", comparison_id="base", metric_name="m", evidence_version="ev-version",
                 boundary_note="Only synthetic", value_text="limited")
    state["claims"] = [dict(claim, claim_id="a", status="citable_restricted"),
                       dict(claim, claim_id="b", status="citation_hold", value_text="blocked")]
    state["conflicts"] = [dict(status="open", target_id="b", conflict_id="conf-1", scope_key="scope",
                               existing_json='{"value_text":"old"}', incoming_json='{"value_text":"new"}')]
    rendered = render_progress_snapshot(ledger, state, compact=True)
    original = render_progress_snapshot(ledger, state)
    for marker in ("Only synthetic", "ev-version", "blocked", "conf-1"):
        assert marker in render_progress_snapshot(ledger, state, brief=True)
        assert marker in rendered
        assert [r for r in rendered.splitlines() if marker in r] == [
            r for r in original.splitlines() if marker in r]
    assert "**blocked**" not in rendered


@pytest.mark.parametrize("profile", ["academic-research", "personal-dev"])
def test_mixed_archive(tmp_path, profile):
    ledger = init_project(tmp_path / "mixed", project_name="Mixed", objective_summary="Check",
                          plan_summary="Compare", profile_name=profile, lang="zh",
                          authority_mode="mcp_server_authority")
    server = LedgerMCPServer(ledger)
    for i in range(500):
        summary = {"run_name": f"trial-{i}", "evidence_uris": [f"ev://sample-{i}"],
                   "validation_scope": ["automated"], "validation_note": f"limit-{i % 2}"}
        if i % 17 == 0:
            summary["drift_flags"] = ["protocol"]
        if i % 19 == 0:
            summary["unknown"] = i
        ledger.record_batch(batch_id=f"sample-{i:04}", plan_id="demo", summary=summary,
                            config_version=f"v{i % 3}", dataset_ref=f"ds{i % 2}",
                            protocol_ref=f"p{i % 3}",
                            execution_status="interrupted" if i % 23 == 0 else "finished",
                            verification_status="pending_verify" if i % 5 == 0 else "verified",
                            manifest_sha256=f"{i:064x}"[::-1])
        if i not in (149, 499):
            continue
        before = ledger.get_ledger_seq()
        bodies = []
        for view in ("full", "compact"):
            response = server.handle_jsonrpc({"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                                              "params": {"name": "get_current_status", "arguments": {"view": view}}})
            result = response["result"]
            body = result["content"][0]["text"]
            assert json.loads(body) == result["structuredContent"]
            assert result["structuredContent"]["ledger_seq"] == before
            bodies.append(body)
        assert ledger.get_ledger_seq() == before
        full, compact = [json.loads(b)["markdown_08"] for b in bodies]
        assert verify_generated_signature(compact)[0]
        assert len(compact.encode()) < len(full.encode())
        for j in range(i + 1):
            name = f"sample-{j:04}"
            assert compact.count(name) == 1
            if any(j % k == 0 for k in (17, 19, 23)):
                assert next(line for line in full.splitlines() if name in line) in compact
        for line in compact.splitlines():
            if " × " not in line:
                continue
            import re
            members = [int(x) for x in re.findall(r"sample-(\d+):", line)]
            assert len({(j % 2, j % 3, j % 5 == 0) for j in members}) == 1
        print(profile, i + 1, "text_bytes", *[len(b.encode()) for b in bodies])
        import os
        if os.getenv("RL_OFFLINE_TOKEN_COUNT") == "1":
            import tiktoken
            tok = tiktoken.get_encoding("o200k_base")
            print(profile, i + 1, "o200k_base", *[len(tok.encode_ordinary(b)) for b in bodies])
