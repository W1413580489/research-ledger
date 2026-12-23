"""Offline after caching o200k_base. Run with PYTHONPATH=src and optional tiktoken installed."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import tiktoken

from research_ledger.evidence_store import EvidenceStore
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project


def fixture(root, runs, tasks, tagged):
    ledger = init_project(root, project_name="Synthetic handoff", objective_summary="Compare views",
                          plan_summary="Synthetic only", profile_name="personal-dev",
                          authority_mode="mcp_server_authority", lang="zh")
    for i in range(runs):
        bid = f"run-{i:03}"
        summary = {}
        if i < tagged:
            task = i % tasks
            summary["timeline_group"] = dict(task_id=f"task-{task}", task_title=f"验证目标 {task}",
                                             group_id="regression", group_title="回归")
        if i < min(tasks, 5):
            path = root / "evidence/runs" / f"{bid}.txt"
            path.write_text(f"Synthetic run {i}", encoding="utf8")
            EvidenceStore(ledger).register_file(source_path=path, evidence_id=bid, summary={"batch_id":bid})
        args = dict(batch_id=bid, plan_id="demo", manifest_sha256=f"{i:064x}", summary=summary)
        ledger.record_batch(**args, execution_status="interrupted" if i%13 == 0 else "finished",
                            verification_status="pending_verify" if i%3 == 0 else "verified")
        if i%26 == 0:
            ledger.record_batch(**args, execution_status="finished", verification_status="verified")
    return ledger


def measure(ledger, tokenizer):
    server = LedgerMCPServer(ledger, mode="review-only", default_role="agent")
    seq = ledger.get_ledger_seq()
    views = {}
    for name, opts in [("full", {}), ("grouped", {"grouped":True}), ("handoff", {"handoff":True}),
                       ("one_task", {"handoff":True, "plan_id":"demo", "task_id":"task-0"})]:
        response = server.handle_jsonrpc({"jsonrpc":"2.0", "id":1, "method":"tools/call",
                                          "params":{"name":"review_timeline", "arguments":opts}})
        result = response["result"]
        assert not result["isError"]
        data = result["structuredContent"]
        assert data["selected_seq"] == seq
        if name == "one_task":
            assert len(data["tasks"]) == 1
        text = result["content"][0]["text"]
        assert json.loads(text) == data
        body = json.dumps(response, ensure_ascii=False)
        views[name] = {"text_bytes":len(text.encode()), "text_tokens":len(tokenizer.encode_ordinary(text)),
                       "rpc_bytes":len(body.encode()), "rpc_tokens":len(tokenizer.encode_ordinary(body))}
    assert ledger.get_ledger_seq() == seq
    return dict(selected_seq=seq, views=views)


if __name__ == "__main__":
    tokenizer = tiktoken.get_encoding("o200k_base")
    report = {"tiktoken":tiktoken.__version__, "encoding":tokenizer.name}
    for name, runs, tasks, tagged in [("mixed",167,5,150), ("one_run_per_task",30,30,30)]:
        with TemporaryDirectory() as tmp:
            ledger = fixture(Path(tmp), runs, tasks, tagged)
            report[name] = dict(runs=runs, tasks=tasks, tagged=tagged, **measure(ledger, tokenizer))
    print(json.dumps(report, indent=2))
