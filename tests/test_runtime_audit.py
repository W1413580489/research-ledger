import json
import platform

import pytest

from research_ledger.cli import main
from research_ledger.evidence_store import EvidenceStore
from research_ledger.project import init_project, reconcile_workspace
from research_ledger.runtime_audit import audit_run, observe_run, runtime_environment


@pytest.fixture
def case(tmp_path):
    ledger = init_project(tmp_path / "archive", project_name="Test", objective_summary="audit",
                          plan_summary="Compare", profile_name="academic-research")
    ledger.upsert_draft_plan(plan_id="plan", title="Trial", dataset_ref="d", protocol_ref="p")
    manifest = dict(plan_id="plan", batch_id="b", dataset_ref="d", protocol_ref="p",
                    summary={"parameters": {"seed": 1, "cfg": {"size": 2}},
                             "expected_environment": {"python": platform.python_version()}})
    return ledger, manifest


def capture(m, **changes):
    args = dict(parameters=m["summary"]["parameters"], dataset_ref="d", protocol_ref="p")
    return observe_run(m, **{**args, **changes})


def test_runtime_override_order(case):
    ledger, m = case
    params = m["summary"]["parameters"]
    env = dict(params, seed=2)
    cli = dict(params, seed=3)
    obs = capture(m, stages=[("env", env), ("cli", cli)], parameters=params)
    report = audit_run(ledger, m, obs)
    assert report["overrides"] == [dict(source=k, fields=["seed"]) for k in ("env", "cli", "effective")]
    assert report["checks"]["param:seed"]["status"] == "pass"
    obs = capture(m, parameters=dict(seed=True, cfg={"size": 3}, extra="private-text"),
                  dataset_ref="other", protocol_ref=None)
    assert "private-text" not in json.dumps(obs)
    checks = audit_run(ledger, m, obs)["checks"]
    for field in ("param:seed", "param:cfg", "runtime:dataset_ref"):
        assert checks[field]["status"] == "fail"
    assert checks["runtime:protocol_ref"]["status"] == checks["param:extra"]["status"] == "unknown"


def test_env_and_wrong_capture(case):
    ledger, m = case
    m["summary"]["expected_environment"] = {"python": "0.0", "package:missing-rl-fixture": "1"}
    obs = capture(m, packages=["missing-rl-fixture"])
    checks = audit_run(ledger, m, obs)["checks"]
    assert checks["env:python"]["status"] == "fail"
    assert checks["env:package:missing-rl-fixture"]["status"] == "unknown"
    assert runtime_environment()["python"] == platform.python_version()
    assert audit_run(ledger, dict(m, batch_id="other"), obs)["checks"]["runtime"]["status"] == "fail"
    obs["captured_at"] = "2999-01-01T00:00:00Z"
    assert audit_run(ledger, m, obs)["checks"]["runtime"]["status"] == "fail"
    m["summary"]["environment_snapshot"] = {"capture_stage": "reconcile"}
    assert audit_run(ledger, m)["checks"]["runtime"]["status"] == "unknown"


def test_evidence_currency_and_visibility(case):
    ledger, m = case
    store = EvidenceStore(ledger)
    path = ledger.root / "sample.txt"
    path.write_text("sample", encoding="utf8")
    v1 = store.register_file(source_path=path, evidence_id="sample")
    store.register_file(source_path=path, evidence_id="expired", summary={"expires_at": "2000-01-01T00:00:00Z"})
    store.register_file(source_path=path, evidence_id="restricted", visibility="holdout_isolated")
    path.write_text("update", encoding="utf8")
    v2 = store.register_file(source_path=path, evidence_id="sample", on_content_change="new_version")
    m["summary"]["evidence_uris"] = [v1["uri"], v1["pinned_uri"], v2["uri"], "ev://expired",
                                     "ev://restricted", "ev://absent", v2["uri"] + "@sha256:bad"]
    checks = audit_run(ledger, m)["checks"]
    assert [checks[f"evidence:{i}"]["status"] for i in range(7)] == [
        "fail", "pass", "pass", "fail", "unknown", "unknown", "fail"]
    assert checks["evidence:1"]["newer_visible_version"]
    assert checks["evidence:4"] == checks["evidence:5"]
    assert "expired" in checks["evidence:3"]["reasons"]
    blob = ledger.store_dir / v2["sha256"][:2] / v2["sha256"]
    blob.write_bytes(b"changed")
    assert "content_changed" in audit_run(ledger, m)["checks"]["evidence:2"]["reasons"]
    blob.unlink()
    assert audit_run(ledger, m)["checks"]["evidence:2"]["status"] == "fail"


def test_cli_runtime_and_reconcile(case, capsys):
    ledger, m = case
    root = ledger.root / "evidence/runs/b"
    root.mkdir()
    f, o = root / "run_manifest.json", root / "observation.json"
    args = ["--root", str(ledger.root), "--expect-project", ledger.get_meta_snapshot()["project_uuid"],
            "lint", "--manifest", str(f)]
    obs = capture(m)
    m["artifacts"] = [{"path": o.name, "evidence_id": "observation"}]
    f.write_text(json.dumps(m), encoding="utf8")
    o.write_text(json.dumps(obs), encoding="utf8")
    assert main(args) == 3
    assert main(args + ["--observed", str(o)]) == 3
    assert reconcile_workspace(ledger)["ingested_batches"] == ["b"]
    before = ledger.fetch_all_state()
    assert json.loads(before["batches"][0]["summary_json"])["environment_snapshot"]["capture_stage"] == "reconcile"
    capsys.readouterr()
    assert main(args + ["--observed", str(o)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["checks"]["evidence:0"]["status"] == "pass"
    assert report["checks"]["registered_manifest"]["status"] == "pass"
    assert main(args) == 3
    o.write_text(json.dumps(obs, indent=2), encoding="utf8")
    assert main(args + ["--observed", str(o)]) == 2
    o.write_text(json.dumps(obs), encoding="utf8")
    f.write_text(json.dumps(m, indent=2), encoding="utf8")
    assert main(args + ["--observed", str(o)]) == 2
    f.write_text('{"batch_id": "a", "batch_id": "b"}', encoding="utf8")
    assert main(args) == 1
    assert ledger.fetch_all_state() == before


def test_process_capture(case, tmp_path, monkeypatch):
    """A child resolves a real environment override and CLI flag before computing a result."""
    import os
    import subprocess
    import sys

    ledger, m = case
    monkeypatch.setenv("RL_TRIAL_SEED", "7")
    monkeypatch.setenv("RL_UNRELATED", "not-in-report")
    code = """
import argparse, json, os, sys
from research_ledger.runtime_audit import observe_run
manifest = json.load(sys.stdin)
base = manifest["summary"]["parameters"]
env = dict(base, seed=int(os.environ["RL_TRIAL_SEED"]))
parser = argparse.ArgumentParser()
parser.add_argument("--seed", default=env["seed"], type=int)
final = dict(env, seed=parser.parse_args().seed)
obs = observe_run(manifest, dataset_ref="d", protocol_ref="p", parameters=final,
                  stages=[("environment", env), ("cli", final)])
print(json.dumps([obs, final["seed"] * final["cfg"]["size"]]))
"""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    raw = subprocess.check_output([sys.executable, "-c", code, "--seed", "5"],
                                  input=json.dumps(m), text=True, cwd=tmp_path, env=env)
    assert "not-in-report" not in raw
    obs, value = json.loads(raw)
    assert value == 10
    report = audit_run(ledger, m, obs)
    assert [v["source"] for v in report["overrides"]] == ["environment", "cli"]
    assert report["checks"]["param:seed"]["status"] == "fail"
    assert report["checks"]["env:python"]["status"] == "pass"


def test_no_assumptions(case):
    ledger, m = case
    obs = capture(m)
    obs.pop("captured_at")
    assert audit_run(ledger, m, obs)["checks"]["runtime"]["status"] == "unknown"
    m["summary"].clear()
    observed = observe_run(
        m, parameters={}, dataset_ref="d", protocol_ref="p")
    report = audit_run(ledger, m, observed)
    assert report["checks"]["environment"]["status"] == "unknown"
    assert report["checks"]["parameters"]["status"] == "unknown"


def test_easy_capture(case, capsys):
    from argparse import Namespace
    from importlib.metadata import version
    from research_ledger.runtime_audit import save_observation

    ledger, m = case
    root = ledger.root / "evidence/runs/b"
    root.mkdir()
    m["summary"]["expected_environment"]["package:pytest"] = version("pytest")
    m["artifacts"] = [{"path": "observation.json", "evidence_id": "obs"}]
    manifest = root / "run_manifest.json"
    manifest.write_text(json.dumps(m), encoding="utf8")
    original = manifest.read_bytes()
    args = ["--root", str(ledger.root), "lint", "--run-dir", str(root)]
    assert main(args) == 3
    assert main(args + ["--observed", "unused"]) == 1
    params = Namespace(seed=1, cfg={"size": 2}, unrelated_private=object())
    kwargs = dict(dataset_ref="d", protocol_ref="p")
    path = save_observation(root, params, stages=[("env", Namespace(seed=2))], **kwargs)
    assert manifest.read_bytes() == original
    assert "unrelated_private" not in path.read_text("utf8")
    with pytest.raises(FileExistsError):
        save_observation(root, params, **kwargs)
    assert reconcile_workspace(ledger)["ingested_batches"] == ["b"]
    capsys.readouterr()
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["checks"]["env:package:pytest"]["status"] == "pass"
    assert report["overrides"][0]["source"] == "env"


def test_easy_explicit_dict(case, tmp_path):
    from research_ledger.runtime_audit import save_observation

    ledger, m = case
    (tmp_path / "run_manifest.json").write_text(json.dumps(m), encoding="utf8")
    params = dict(m["summary"]["parameters"], extra=42)
    kwargs = dict(dataset_ref=None, protocol_ref="p")
    with pytest.raises(ValueError):
        save_observation(tmp_path, dict(params, extra=float("nan")), **kwargs)
    path = save_observation(tmp_path, params, **kwargs)
    report = audit_run(ledger, m, json.loads(path.read_text("utf8")))
    assert report["checks"]["runtime:dataset_ref"]["status"] == "unknown"
    assert report["checks"]["param:extra"]["status"] == "unknown"
