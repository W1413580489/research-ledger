"""Read-only timeline grouping and client compatibility."""
import hashlib
import json
import shutil
import subprocess

import pytest

from research_ledger.adapters import SUPPORTED_CLIENTS, generate_client_config
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.review import _extract_model_params
from research_ledger.timeline_groups import build_group_index


def tag(group="series"):
    return {"timeline_group": {"task_id": "quality", "task_title": "Quality",
                               "group_id": group, "group_title": group}}


@pytest.mark.parametrize("profile", ["academic-research", "personal-dev"])
def test_grouped_replay_is_read_only(tmp_path, profile):
    ledger = init_project(tmp_path, project_name="Synthetic", objective_summary="demo",
                          plan_summary="test", profile_name=profile)
    server = LedgerMCPServer(ledger, mode="review-only")
    evidence = tmp_path / "evidence/runs/log.txt"
    evidence.write_bytes(b"synthetic evidence")
    for i in range(11):
        ledger.record_batch(batch_id=f"run-{i}", plan_id="plan", manifest_sha256=f"{i:064x}",
                            execution_status="interrupted" if i == 0 else "finished",
                            verification_status="pending_verify", summary=tag(str(i % 4)))
    ledger.record_batch(batch_id="run-0", plan_id="plan", manifest_sha256="0"*64,
                        execution_status="finished", verification_status="verified", summary=tag("0"))
    ledger.record_batch(batch_id="run-legacy", plan_id="plan", manifest_sha256="a"*64,
                        execution_status="finished", verification_status="pending_verify")
    before = ledger.fetch_all_state()
    digest = hashlib.sha256(evidence.read_bytes()).digest()
    raw = server.call_tool("review_timeline", {})
    view = server.call_tool("review_timeline", {"grouped": True})
    assert view["event_count"] == len(raw["timeline_nodes"])
    tasks = [t for t in view["items"] if t["kind"] == "task"]
    task, = tasks
    assert len(task["groups"]) == 4 and task["run_count"] == 11
    assert task["exception_runs"] == 1 and task["pending_runs"] == 10
    assert task["event_count"] == 12
    seqs = [n["last_seq"] for n in view["items"] if n["kind"] == "event"]
    assert view["items"][-1]["node"]["title"] == "run-legacy"
    for group in task["groups"]:
        for run in group["runs"]:
            seqs.extend(run["sequences"])
    assert sorted(seqs) == [n["ledger_seq"] for n in raw["timeline_nodes"]]
    old = server.call_tool("review_timeline", {"grouped": True, "at_seq": task["first_seq"]})
    assert old["items"][-1]["run_count"] == old["items"][-1]["pending_runs"] == 1
    assert old["items"][-1]["groups"][0]["runs"][0]["execution_status"] == "interrupted"
    assert "navigation_tasks" not in raw
    params = {"at_seq": task["first_seq"]}
    replay = server.call_tool("review_timeline", params)
    nav = server.call_tool("review_timeline", {**params, "navigation": True})
    assert nav.pop("navigation_tasks") == [old["items"][-1]]
    assert nav == replay
    assert server.call_tool("review_timeline", {}) == raw
    assert ledger.fetch_all_state() == before
    assert hashlib.sha256(evidence.read_bytes()).digest() == digest
    assert _extract_model_params(tag()) == {}


def test_boundaries_and_conflicting_labels():
    nodes = [{"ledger_seq": i} for i in range(1, 7)]
    batches = {i: dict(batch_id=str(i), plan_id="p", summary=tag(), execution_status="finished",
                       verification_status="pending_verify") for i in range(1, 7)}
    batches[2]["plan_id"] = "other"
    batches[3]["protocol_ref"] = "other"
    batches[4]["dataset_ref"] = "other"
    batches[5]["summary"] = {"timeline_group": []}
    batches[6]["summary"]["timeline_group"]["task_title"] = "renamed"
    assert len(build_group_index(nodes, batches, 4)["items"]) == 4
    assert [t["kind"] for t in build_group_index(nodes, batches, 6)["items"]] == [
        "event", "task", "task", "task", "event", "event"]


@pytest.mark.parametrize("client", SUPPORTED_CLIENTS)
def test_review_client_config(client):
    config = generate_client_config(client, mode="full", with_review=True, multi_project=True)
    assert "--multi-project" in config["content"] and "--with-review" in config["content"]


@pytest.mark.parametrize("transport,lang", [("mcp_app", "en"), ("local_http", "zh")])
def test_timeline_navigation_modes(transport, lang):
    from research_ledger.review_ui import render_research_review_html

    html = render_research_review_html(transport=transport, lang=lang)
    if not shutil.which("node"):
        pytest.skip("Node required for panel logic")
    script = html[html.index("function timelineRows("):html.index("function taskOverview(")]
    probe = """
const assert = require("node:assert/strict");
let tlQuery="", tlMatches=[], tlMode="tasks";
const nodes=[1,2,3,4,5].map(i=>({ledger_seq:i,title:"batch-"+i,date_key:i<4?"2025-01":"2025-02"}));
const timelineData={navigation_tasks:[{title:"Sample",groups:[
 {title:"Replicate",runs:[{sequences:[1,4]},{sequences:[3]}]},
 {title:"Repair",runs:[{sequences:[5]}]}
]}]};
const rows=timelineRows(nodes,1);
assert.deepEqual(rows.map(r=>r.ledger_seq),[2,5]);
assert.equal(rows[1].active,true);
assert.equal(rows[1].first.date_key,"2025-01");
tlMode="groups";
assert.deepEqual(timelineRows(nodes,4).map(r=>r.ledger_seq),[2,4,5]);
tlMode="all";
assert.deepEqual(timelineRows(nodes,3),nodes);
tlMode="tasks";tlQuery="batch-3";
assert.deepEqual(timelineRows(nodes,3)[0].children[0].children,[nodes[2]]);
tlQuery="replicate";timelineRows(nodes,4);
assert.deepEqual(tlMatches.map(n=>n.ledger_seq),[1,3,4]);
tlQuery="absent";assert.equal(timelineRows(nodes,4).length,0);
tlQuery="";delete timelineData.navigation_tasks;
assert.deepEqual(timelineRows(nodes,1),nodes);
"""
    subprocess.run(["node", "-"], input=script+probe, encoding="utf-8", check=True, timeout=15)

@pytest.mark.parametrize("profile", ["personal-dev", "academic-research"])
def test_registration_paths_and_legacy_update(tmp_path, profile):
    from research_ledger.project import reconcile_workspace

    ledger = init_project(tmp_path, project_name="Demo", objective_summary="test",
                          plan_summary="test", profile_name=profile)
    server = LedgerMCPServer(ledger, role_tokens={"reviewer": "evaluator"})
    tool = next(t for t in server.tool_definitions() if t["name"] == "record_batch")
    schema = tool["inputSchema"]
    assert "summary" not in schema["required"]
    fields = schema["properties"]["summary"]["properties"]
    assert ("validation_scope" in fields) == (profile == "personal-dev")
    assert set(fields["timeline_group"]["properties"]) == set(tag()["timeline_group"])
    assert "summary.timeline_group" in (tmp_path / "AGENTS.md").read_text("utf8")
    common = dict(plan_id="plan", execution_status="finished", verification_status="pending_verify",
                  dataset_ref="v1", protocol_ref="p1")
    first = dict(common, batch_id="seed-1", manifest_sha256="a"*64, summary=dict(tag(), seed=1))
    server.call_tool("record_batch", first)
    run = tmp_path / "evidence/runs/second"
    run.mkdir()
    manifest = dict(common, batch_id="seed-2", summary=dict(tag(), seed=2))
    (run / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    assert reconcile_workspace(ledger)["ingested_batches"] == ["seed-2"]
    assert not reconcile_workspace(ledger)["changed"]
    review = LedgerMCPServer(ledger, mode="review-only")

    def tasks():
        view = review.call_tool("review_timeline", {"grouped": True})
        return [item for item in view["items"] if item["kind"] == "task"]

    task, = tasks()
    assert task["run_count"] == task["pending_runs"] == 2
    cutoff = task["last_seq"]
    server.call_tool("record_batch", dict(first, verification_status="verified"), auth_token="reviewer")
    task, = tasks()
    assert (task["event_count"], task["run_count"], task["pending_runs"]) == (3, 2, 1)
    # A same-manifest update inherits the stored label without touching prior events.
    server.call_tool("record_batch", dict(common, batch_id="seed-2", verification_status="verified",
                                         manifest_sha256=hashlib.sha256((run / "run_manifest.json").read_bytes()).hexdigest()),
                     auth_token="reviewer")
    remaining, = tasks()
    assert [r["batch_id"] for r in remaining["groups"][0]["runs"]] == ["seed-1", "seed-2"]
    assert remaining["pending_runs"] == 0
    past = review.call_tool("review_timeline", {"grouped": True, "at_seq": cutoff})
    assert [t["pending_runs"] for t in past["items"] if t["kind"] == "task"] == [2]

def test_long_list_pages_and_selection():
    from research_ledger.review_ui import render_research_review_html

    if not shutil.which("node"):
        pytest.skip("Node required for panel logic")
    html = render_research_review_html()
    script = html[html.index("function timelinePage("):html.index("function taskOverview(")]
    probe = """
const assert = require("node:assert/strict");
const IS_EN=false;
const document={createElement:()=>({children:[],style:{},
 appendChild(item){this.children.push(item)}, replaceChildren(){this.children=[]}})};
const root=document.createElement(), draw=(n,p)=>p.appendChild(n);
timelinePage(root,Array.from({length:10000},(_,i)=>i),draw,9999);
const [bar,page]=root.children, [prev,count,next]=bar.children;
assert.equal(page.children.at(-1),9999);
assert.equal(next.disabled,true);
prev.onclick();
assert.equal(page.children.length,60);
assert.equal(page.children.at(-1),9959);
next.onclick();
assert.equal(page.children[0],9960);
const small=document.createElement();
timelinePage(small,[1,2],draw);
assert.deepEqual(small.children,[1,2]);
"""
    subprocess.run(["node","-"], input=script+probe, encoding="utf8", check=True, timeout=15)
    assert "JSON.stringify(res))" not in html
    assert "showBanner(timelineData.profile_notice" not in html
