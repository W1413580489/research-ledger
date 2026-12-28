"""Local, scoped batch receipts and rejection before remote resolution."""
import hashlib
import json

import pytest

from research_ledger.cli import main
from research_ledger.project import init_project, reconcile_workspace


@pytest.fixture
def archive(tmp_path):
    return init_project(tmp_path, project_name="demo", objective_summary="test", plan_summary="test")


def run(ledger, bid, **changes):
    folder = ledger.root / "evidence/runs" / bid
    folder.mkdir(parents=True)
    (folder / "data.txt").write_text(bid, encoding="utf8")
    data = dict(batch_id=bid, plan_id="test", artifacts=[dict(path="data.txt", evidence_id=bid)])
    data.update(changes)
    manifest = folder / "run_manifest.json"
    manifest.write_text(json.dumps(data), encoding="utf8")
    return manifest


def read(ledger, *ids):
    return reconcile_workspace(ledger, readback=list(ids), capture_env=False)


def test_selected_batch_and_repeat(archive):
    run(archive, "skip")
    a = run(archive, "a", execution_status="failed_tech")
    run(archive, "b", execution_status="interrupted", summary={"drift_flags": ["protocol"]})
    result = read(archive, "a", "b")
    assert result["ingested_batches"] == ["a", "b"]
    first, second = result["readback"]
    assert first["execution_status"] == "failed_tech" and second["drift"]
    assert first["manifest_sha256"] == hashlib.sha256(a.read_bytes()).hexdigest()
    assert second["execution_status"] == "interrupted"
    assert first["verification_status"] == "pending_verify"
    assert first["evidence"] == [dict(evidence_id="a", availability="hosted_available",
                                      sha256=hashlib.sha256(b"a").hexdigest())]
    assert not archive.fetch_progress_state()["claims"]
    again = read(archive, "a", "b")
    assert not again["changed"] and again["readback"] == result["readback"]
    assert again["ledger_seq"] == result["ledger_seq"]
    assert reconcile_workspace(archive, capture_env=False)["ingested_batches"] == ["skip"]


@pytest.mark.parametrize("changes", [
    {"artifacts": ["missing.txt"]}, {"verification_status": "verified"},
    {"artifacts": [dict(path="data.txt", visibility="holdout_isolated")]},
    {"artifacts": ["data.txt", "data.txt"]}, {"batch_id": "other"},
    {"summary": {"evidence_uris": ["ev://hidden"]}}, {"manifest_sha256": "0"*64},
])
def test_preflight(archive, changes):
    run(archive, "a")
    run(archive, "b", **changes)
    seq = archive.get_ledger_seq()
    with pytest.raises(ValueError):
        read(archive, "a", "b")
    assert archive.get_ledger_seq() == seq


@pytest.mark.parametrize("source", ["manifest", "file", "hosted"])
def test_changed_inputs_or_copy(archive, source):
    manifest = run(archive, "a")
    seq = read(archive, "a")["ledger_seq"]
    ev, = archive.fetch_all_state()["evidence"]
    path = {"manifest": manifest, "file": manifest.parent / "data.txt",
            "hosted": archive.store_dir / ev["store_rel_path"]}[source]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        read(archive, "a")
    assert archive.get_ledger_seq() == seq


def test_local_cli(archive, monkeypatch, capsys):
    run(archive, "a")
    args = ["--root", str(archive.root), "--expect-project", archive.get_meta_snapshot()["project_uuid"],
            "reconcile", "--readback", "a"]
    seq = archive.get_ledger_seq()
    monkeypatch.setenv("RESEARCH_LEDGER_REMOTE_URL", "https://invalid.invalid")
    assert main(args) == 1
    monkeypatch.delenv("RESEARCH_LEDGER_REMOTE_URL")
    assert main(args + ["--summary"]) == 1
    assert main(args[:2] + args[4:]) == 1
    assert main(args[:-1] + ["../bad"]) == 1
    assert archive.get_ledger_seq() == seq
    capsys.readouterr()
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["readback"][0]["batch_id"] == "a"



def test_existing_restricted_id(archive):
    from research_ledger.evidence_store import EvidenceStore

    path = run(archive, "a")
    EvidenceStore(archive).register_file(source_path=path, evidence_id="a", visibility="holdout_isolated")
    seq = archive.get_ledger_seq()
    with pytest.raises(ValueError, match="Incompatible"):
        read(archive, "a")
    assert archive.get_ledger_seq() == seq


def test_versioned_evidence_and_empty_run(archive):
    run(archive, "a")
    read(archive, "a")
    run(archive, "b", artifacts=[dict(path="data.txt", evidence_id="a", on_content_change="new_version")])
    run(archive, "c", artifacts=[])
    first, second, third = read(archive, "a", "b", "c")["readback"]
    assert first["evidence"][0]["evidence_id"] == "a"
    assert second["evidence"][0]["evidence_id"] == "a@v2"
    assert not third["evidence"]

