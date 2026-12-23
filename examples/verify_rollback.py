"""Round-trip two trusted wheels on fresh archives, without installing into the host Python."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_candidate(wheel):
    version = tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf8"))["project"]["version"]
    with zipfile.ZipFile(wheel) as z:
        metadata, = [n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
        assert f"Version: {version}" in z.read(metadata).decode().splitlines()
        files = [p for p in (ROOT/"src/research_ledger").rglob("*") if p.suffix in (".py",".json",".md")]
        for path in files:
            assert z.read(path.relative_to(ROOT/"src").as_posix()) == path.read_bytes(), path
        plugins = list((ROOT/"plugins/antigravity").glob("*/plugin.json"))
        assert len(plugins) == 3
        for p in plugins:
            assert json.loads(p.read_text(encoding="utf8"))["version"] == version.replace(".dev", "-dev.")
        print("candidate", version, digest(wheel), "matched files", len(files))


def phase(phase_name, work, profile):
    from research_ledger import ResearchLedger
    from research_ledger.evidence_store import EvidenceStore
    from research_ledger.exporter import export_review_pack
    from research_ledger.mcp_server import LedgerMCPServer
    from research_ledger.project import init_project
    from research_ledger.review import build_timeline_replay_view

    root = work/"archive"
    if phase_name == "old":
        ledger = init_project(root, project_name="Synthetic", objective_summary="Check", plan_summary="Demo",
                              profile_name=profile, authority_mode="mcp_server_authority")
        for tag, vis in [("open","public"), ("held","holdout_isolated"), ("blind","blind_restricted")]:
            path = root/"evidence/runs"/(tag+".txt")
            path.write_bytes(("P6-artifact-"+tag).encode())
            EvidenceStore(ledger).register_file(source_path=path, evidence_id=tag,
                                                visibility=vis, summary={"batch_id":"a"})
    else:
        ledger = ResearchLedger(root)
    old = phase_name in ("old","rollback")
    server = LedgerMCPServer(ledger, mode="review-only", default_role="agent")
    schema = next(t for t in server.tool_definitions() if t["name"]=="review_timeline")
    assert ("handoff" in schema["inputSchema"]["properties"]) == (not old)
    args = dict(plan_id="p", manifest_sha256="a"*64, execution_status="finished",
                verification_status="pending_verify")
    record = work/"prior.jsonl"
    if phase_name != "old":
        assert ledger.get_meta_snapshot()["project_uuid"] == (work/"uuid").read_text()
        assert ledger.export_jsonl(work/"actual.jsonl").read_bytes() == record.read_bytes()
    if phase_name == "old":
        (work/"uuid").write_text(ledger.get_meta_snapshot()["project_uuid"])
        for bid in ("a","b"):
            ledger.record_batch(batch_id=bid, **args)
    elif phase_name == "upgrade":
        from research_ledger.timeline_history import prepare
        uid, events = ledger.read_event_prefix()
        tag = dict(task_id="t",task_title="Task",group_id="g",group_title="Group")
        link = prepare(events,uid,batch_ids=["a","b"],timeline_group=tag)
        ledger.confirm_history_link(link,actor="human_approver")
        ledger.record_batch(batch_id="c",summary={"timeline_group":tag},**args)
    elif phase_name == "rollback":
        assert len(build_timeline_replay_view(ledger)["state_at_seq"]["batches"]) == 3
        ledger.record_batch(batch_id="d",**args)
    else:
        from research_ledger.timeline_history import prepare
        summary = server.call_tool("review_timeline",{"handoff":True})
        assert summary["tasks"][0]["run_count"] == 3 and summary["archive_ungrouped_runs"] == 1
        uid, events = ledger.read_event_prefix()
        ledger.confirm_history_link(prepare(events,uid,undo=events[6]["event_id"]),actor="human_approver")
        assert server.call_tool("review_timeline",{"handoff":True})["archive_ungrouped_runs"] == 3
        assert server.call_tool("review_timeline",{"handoff":True,"at_seq":8})["tasks"][0]["run_count"] == 3
    raw = server.call_tool("review_timeline",{})
    assert "navigation_tasks" not in raw
    before = ledger.fetch_all_state()
    assert len(before["evidence"]) == 3
    for row in before["evidence"]:
        path = ledger.store_dir / row["store_rel_path"]
        assert path.read_bytes() == ("P6-artifact-"+row["evidence_id"]).encode()
        assert digest(path) == row["sha256"]
    dest = work/phase_name
    export_review_pack(ledger,dest,allowed_visibilities=["public"])
    manifest = json.loads((dest/"REVIEW_PACK_MANIFEST.json").read_text(encoding="utf8"))
    ev, = manifest["evidence_manifest"]
    assert ev["evidence_id"]=="open" and digest(dest/ev["pack_path"]) == ev["sha256"]
    for name, expected in manifest["files"].items():
        data = (dest/name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == expected
        assert b"P6-artifact-held" not in data and b"P6-artifact-blind" not in data
    assert before == ledger.fetch_all_state()
    prior = record.read_bytes() if record.exists() else b""
    assert ledger.export_jsonl(record).read_bytes().startswith(prior)
    print(profile,phase_name,ledger.get_ledger_seq(),len(manifest["files"]),flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if sys.argv[1] == "--phase":
        sys.path.insert(0,sys.argv[2])
        phase(sys.argv[3], Path(sys.argv[4]), sys.argv[5])
    else:
        previous, candidate = map(Path, sys.argv[1:])
        assert digest(previous)=="30157f63f0fb2bc19dbfa895299efc3ba996594f34f406bd4786dc6abd6e6801"
        assert digest(candidate) != digest(previous)
        check_candidate(candidate)
        with tempfile.TemporaryDirectory() as tmp:
            for label, wheel in [("old",previous),("current",candidate)]:
                with zipfile.ZipFile(wheel) as z:
                    z.extractall(Path(tmp)/label)
            for profile in ["personal-dev","academic-research"]:
                work = Path(tmp)/profile
                work.mkdir()
                for stage in ["old","upgrade","rollback","return"]:
                    label = "old" if stage in ("old","rollback") else "current"
                    subprocess.run([sys.executable,"-I","-B",__file__,"--phase",Path(tmp)/label,
                                    stage,work,profile],check=True)
