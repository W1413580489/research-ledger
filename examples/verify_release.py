"""Release rehearsal on synthetic data only. Run with PYTHONPATH=src and Node available."""
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from research_ledger import PermissionDeniedError
from research_ledger.adapters import SUPPORTED_CLIENTS, generate_client_config
from research_ledger.evidence_store import EvidenceStore
from research_ledger.exporter import export_review_pack
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.render import render_timeline
from research_ledger.review_ui import render_research_review_html

VIS = ("public", "blind_restricted", "holdout_isolated")


def sample(i):
    tag = dict(task_id=f"task-{i%12:02}", task_title=f"Study {i%12:02}",
               group_id=f"group-{i//24%3}", group_title=f"Series {i//24%3}")
    summary = {"seed": i, "timeline_group": tag} if i < 9700 else {}
    if 200 <= i < 210:
        summary["retry_of"] = f"run-{i-200:04}"
    return dict(batch_id=f"run-{i:04}", plan_id=f"plan-{i//12%2}", summary=summary,
                manifest_sha256=hashlib.sha256(f"manifest-{i}".encode()).hexdigest(),
                dataset_ref="data-1", protocol_ref="v1" if i < 4800 else "v2")


def populate(root, profile):
    clock = datetime(2025, 1, 1, tzinfo=timezone.utc)
    with patch("research_ledger.db.utc_now", new=lambda: clock.isoformat()):
        ledger = init_project(root, project_name="P6 synthetic", objective_summary="Controlled rehearsal",
                              plan_summary="Mixed timeline", profile_name=profile,
                              authority_mode="mcp_server_authority")
        for i, visibility in enumerate(VIS):
            path = root / "evidence/runs" / f"artifact-{i}.txt"
            path.write_bytes(f"fixture-{i}\n".encode())
            EvidenceStore(ledger).register_file(source_path=path, evidence_id=f"sample-{i}",
                                                visibility=visibility, summary={"batch_id":"run-0000"})
        for i in range(9800):
            clock += timedelta(minutes=12)
            status = "interrupted" if i < 196 or i % 211 == 0 else "failed_tech" if i % 251 == 0 else "finished"
            ledger.record_batch(**sample(i), execution_status=status, verification_status="pending_verify")
        for i in range(196):
            clock += timedelta(minutes=12)
            ledger.record_batch(**sample(i), execution_status="finished", verification_status="verified")
    assert ledger.get_ledger_seq() == 10000
    return ledger


def locate(nav):
    html = render_research_review_html()
    js = html[html.index("function timelineRows("):html.index("function taskOverview(")]
    probe = """
const data = JSON.parse(require("fs").readFileSync(0,"utf8"));
const nodes = data.timeline_nodes, out = {};
let timelineData = data, tlQuery = "", tlMatches = [], tlMode = "tasks";
for (const mode of ["all","tasks","groups"]) {
  tlMode = mode;
  tlQuery = "";
  const count = timelineRows(nodes,1).length;
  const times = [];
  for (let i=0; i<12; i++) {
    tlQuery = "run-0000";
    const start = performance.now();
    const rows = timelineRows(nodes,1);
    const ms = performance.now()-start;
    if (tlMatches.map(x=>x.ledger_seq).join() !== "5,9805") throw Error("wrong match");
    if (i>=3) times.push(ms);
  }
  out[mode] = {rows:count, locate_run_ms:+times.sort((a,b)=>a-b)[4].toFixed(2)};
}
tlMode="tasks"; tlQuery="task-00";
const lookupTimes=[];
let hits;
for(let i=0;i<12;i++){
  const start=performance.now();
  hits=timelineRows(nodes,1);
  if(i>=3) lookupTimes.push(performance.now()-start);
}
out.tasks.locate_task_ms=+lookupTimes.sort((a,b)=>a-b)[4].toFixed(2);
if(hits.length!==4 || !hits.every(x=>x.branch.task_id==="task-00")) throw Error("task scopes");
console.log(JSON.stringify(out));
"""
    result = subprocess.run(["node","-e",js+probe], input=json.dumps(nav, ensure_ascii=False),
                            encoding="utf8", capture_output=True, timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


def audit_bytes(ledger):
    evidence = ledger.fetch_all_state()["evidence"]
    assert len(evidence) == 3
    for i, row in enumerate(sorted(evidence, key=lambda e:e["evidence_id"])):
        raw = (ledger.store_dir / row["store_rel_path"]).read_bytes()
        assert raw == f"fixture-{i}\n".encode()
        assert hashlib.sha256(raw).hexdigest() == row["sha256"]


def verify_pack(ledger, work):
    dest = work/"public-pack"
    before = ledger.export_jsonl(work/"pack-before.jsonl").read_bytes()
    start = perf_counter()
    export_review_pack(ledger, dest, allowed_visibilities=["public"])
    elapsed = round(perf_counter()-start, 2)
    manifest = json.loads((dest/"REVIEW_PACK_MANIFEST.json").read_text(encoding="utf8"))
    item, = manifest["evidence_manifest"]
    assert item["evidence_id"] == "sample-0" and item["verified"]
    assert (dest/item["pack_path"]).read_bytes() == b"fixture-0\n"
    for name, expected in manifest["files"].items():
        data = (dest/name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected
        assert b"fixture-1\n" not in data and b"fixture-2\n" not in data
    assert ledger.export_jsonl(work/"pack-after.jsonl").read_bytes() == before
    audit_bytes(ledger)
    return dict(files=len(manifest["files"]),seconds=elapsed)


def measure(ledger, work):
    server = LedgerMCPServer(ledger, mode="review-only", default_role="agent")
    before = ledger.fetch_all_state()
    events = before["events"]
    assert [e["ledger_seq"] for e in events] == list(range(1,10001))
    assert len({e["event_id"] for e in events}) == 10000
    assert len(before["batches"]) == 9800 and not before["claims"]
    audit_bytes(ledger)
    export = ledger.export_jsonl(work/"before.jsonl").read_bytes()
    for ev,line in zip(events, export.splitlines(), strict=True):
        item = json.loads(line)
        assert (item["ledger_seq"],item["event_id"],item["payload"]) == (
            ev["ledger_seq"],ev["event_id"],json.loads(ev["payload_json"]))
    for i in (1,2):
        try:
            EvidenceStore(ledger).read_evidence_slice(evidence_ref=f"ev://sample-{i}",role="agent")
        except PermissionDeniedError:
            pass
        else:
            raise AssertionError("restricted evidence visible")
    expected = [(e["ledger_seq"],e["event_id"]) for e in events if e["event_type"] != "evidence_registered"]
    report = {}
    for name, args in [("full",{}),("navigation",{"navigation":True}),("grouped",{"grouped":True}),
                       ("handoff",{"handoff":True}),("one_task",{"handoff":True,"task_id":"task-00","plan_id":"plan-0"}),
                       ("history",{"history_preview":True})]:
        times = []
        for _ in range(3):
            start = perf_counter()
            data = server.call_tool("review_timeline",args)
            body = json.dumps(data,ensure_ascii=False).encode()
            times.append(round(1000*(perf_counter()-start),2))
        assert data["selected_seq"] == 10000
        assert b"sample-1" not in body and b"sample-2" not in body
        report[name] = dict(median_ms=statistics.median(times), samples_ms=times, bytes=len(body))
        if name in ("full","navigation"):
            assert [(n["ledger_seq"],n["event_id"]) for n in data["timeline_nodes"]] == expected
            assert [e["evidence_id"] for e in data["state_at_seq"]["evidence"]] == ["sample-0"]
            if name == "navigation":
                report["panel"] = locate(data)
        elif name == "grouped":
            seqs = []
            for item in data["items"]:
                if item["kind"] == "event":
                    seqs.append(item["last_seq"])
                else:
                    for group in item["groups"]:
                        for run in group["runs"]:
                            seqs.extend(run["sequences"])
                            for s in run["sequences"]:
                                payload = json.loads(events[s-1]["payload_json"])
                                assert payload["batch_id"] == run["batch_id"]
                                assert all(payload[k] == item[k] for k in ("plan_id","dataset_ref","protocol_ref"))
            assert sorted(seqs) == [s for s,_ in expected]
            assert len(data["items"]) == 149
        elif name == "handoff":
            assert len(data["tasks"]) == 48 and data["ungrouped"]["run_count"] == 100
            assert sum(t["run_count"] for t in data["tasks"]) == 9700
            assert sum(t["exception_runs"] for t in data["tasks"]) >= 196
        elif name == "one_task":
            assert len(data["tasks"]) == 2
        else:
            assert sum(g["run_count"] for g in data["candidates"]) == 100
    for seq, status in [(5,"interrupted"),(9804,"interrupted"),(9805,"finished")]:
        replay = server.call_tool("review_timeline", {"at_seq":seq})
        batch = next(b for b in replay["state_at_seq"]["batches"] if b["batch_id"] == "run-0000")
        assert batch["execution_status"] == status
        assert replay["selected_node"]["event_id"] == events[seq-1]["event_id"]
    markdown = render_timeline(ledger)
    assert all(m in markdown for m in ("2025-01","2025-02","2025-03"))
    assert before == ledger.fetch_all_state()
    assert export == ledger.export_jsonl(work/"after.jsonl").read_bytes()
    audit_bytes(ledger)
    report["public_pack"] = verify_pack(ledger, work)
    return report


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for client in SUPPORTED_CLIENTS:
        for mode in ("core", "full", "review-only"):
            config = generate_client_config(client, mode=mode, with_review=True, multi_project=True)
            assert "--multi-project" in config["content"]
            if mode != "review-only":
                assert "--with-review" in config["content"]
    print(platform.platform(), sys.version, flush=True)
    for profile in ("personal-dev","academic-research"):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            ledger = populate(work/"archive", profile)
            print(profile, json.dumps(measure(ledger,work), indent=2), flush=True)
