"""Opt-in observations at the point of use. No execution or approval authority."""
from argparse import Namespace
import json
import platform
import re
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from hashlib import sha256
from pathlib import Path

from .evidence_store import ROLE_ALLOWED_VISIBILITY
from .hashing import canonical_sha256, file_sha256


def runtime_environment(packages=()):
    """Use the current interpreter, never a nearby virtual environment."""
    env = {"python": platform.python_version(), "os": platform.system(),
           "arch": platform.machine(), "implementation": platform.python_implementation()}
    for name in packages:
        try:
            env["package:" + name] = version(name)
        except PackageNotFoundError:
            env["package:" + name] = None
    return env


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON key")
    return obj


def _read(path):
    raw = Path(path).read_bytes()
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    json.dumps(obj, allow_nan=False)
    return _object(obj), sha256(raw).hexdigest()


def lint_files(ledger, manifest_path, observation_path, metric_name):
    manifest, digest = _read(manifest_path)
    observed, observation_digest = _read(observation_path) if observation_path else (None, None)
    report = audit_run(ledger, manifest, observed, metric_name, observation_digest=observation_digest)
    report.update(manifest_sha256=digest, observation_sha256=observation_digest)
    with ledger._tx() as conn:
        stored = conn.execute("SELECT manifest_sha256 FROM batches WHERE batch_id=?",
                              (report["batch_id"],)).fetchone()
    if stored:
        report["checks"]["registered_manifest"] = dict(status=_compare(stored[0], digest))
    if ledger.get_ledger_seq() != report["ledger_seq"]:
        report["checks"]["snapshot"] = dict(status="unknown", reason="ledger_changed_retry")
    return report


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def _fingerprints(values):
    return {key: canonical_sha256(value) if value is not None and value != "" else None
            for key, value in _object(values).items()}


def _declaration(manifest):
    summary = _object(manifest.get("summary", {}))
    return {**{k: manifest.get(k) for k in ("batch_id", "plan_id", "dataset_ref", "protocol_ref",
                                           "config_version")},
            "parameters": _object(summary.get("parameters", {})),
            "expected_environment": _object(summary.get("expected_environment", {})),
            "evidence_uris": summary.get("evidence_uris", [])}


def observe_run(manifest, *, parameters, dataset_ref, protocol_ref, stages=(), packages=()):
    """Call with resolved inputs just before use. Stages are ordered complete parameter snapshots."""
    return {"schema": "rl-runtime-1", "captured_at": datetime.now(timezone.utc).isoformat(),
            "declaration_sha256": canonical_sha256(_declaration(manifest)),
            "refs": _fingerprints(dict(dataset_ref=dataset_ref, protocol_ref=protocol_ref)),
            "parameters": _fingerprints(parameters),
            "stages": [{"source": source, "parameters": _fingerprints(values)} for source, values in stages],
            "environment": runtime_environment(packages)}


def save_observation(run_dir, parameters, *, dataset_ref, protocol_ref, stages=()):
    """Capture at point of use, without modifying the manifest or replacing a previous run."""
    root = Path(run_dir)
    manifest, _ = _read(root / "run_manifest.json")
    declared = _declaration(manifest)
    if not all(isinstance(declared[k], str) and declared[k].strip() for k in ("batch_id", "plan_id")):
        raise ValueError("Expected batch_id and plan_id")

    def select(values):
        # A parser namespace may contain unrelated credentials or local paths.
        if isinstance(values, Namespace):
            return {k: vars(values)[k] for k in declared["parameters"] if k in vars(values)}
        return _object(values)

    packages = [k.removeprefix("package:") for k in declared["expected_environment"]
                if k.startswith("package:")]
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) for name in packages):
        raise ValueError("Invalid package name")
    resolved = select(parameters)
    snapshots = [(source, select(values)) for source, values in stages]
    json.dumps([resolved, snapshots], allow_nan=False)
    observation = observe_run(manifest, parameters=resolved, dataset_ref=dataset_ref,
                              protocol_ref=protocol_ref, stages=snapshots, packages=packages)
    dest = root / "observation.json"
    data = json.dumps(observation, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with dest.open("x", encoding="utf8") as output:
        output.write(data)
    return dest


def _time(value):
    if not isinstance(value, str):
        raise ValueError("Expected timestamp")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("Timestamp needs UTC offset")
    return result


def _evidence(ledger, refs, now, registered, observation_digest):
    if not isinstance(refs, list) or not all(isinstance(r, str) for r in refs):
        raise ValueError("Expected evidence URI list")
    checks = {}
    if not refs:
        return checks
    # Read only visible metadata, not full ledger state or artifact contents.
    allowed = ROLE_ALLOWED_VISIBILITY["agent"]
    placeholders = ",".join("?" for _ in allowed)
    with ledger._tx() as conn:
        rows = conn.execute(
            "SELECT uri, sha256, availability, summary_json, version, "
            "MAX(version) OVER (PARTITION BY COALESCE(logical_key, evidence_id)) AS latest "
            f"FROM evidence WHERE visibility IN ({placeholders})", tuple(allowed))
        wanted = {ref.partition("@sha256:")[0] for ref in refs}
        by_uri = {r["uri"]: r for r in rows if r["uri"] in wanted}
    if registered and observation_digest:
        visible = [by_uri.get(ref.partition("@sha256:")[0]) for ref in registered]
        found = any(r is not None and r["sha256"] == observation_digest for r in visible)
        checks["registered_observation"] = dict(
            status="pass" if found else "unknown" if None in visible else "fail",
            source="batch.evidence_uris")
    store_root = ledger.store_dir
    for index, ref in enumerate(refs):
        key = f"evidence:{index}"
        uri, sep, pin = ref.partition("@sha256:")
        row = by_uri.get(uri)
        if not row:
            checks[key] = dict(status="unknown", reason="unavailable_or_not_visible")
            continue
        digest = row["sha256"]
        newer = row["version"] < row["latest"]
        failures, gaps = [], []
        if sep and (not re.fullmatch("[0-9a-f]{12,64}", pin) or not digest.startswith(pin)):
            failures.append("invalid_pin")
        if newer and not sep:
            failures.append("superseded_unpinned")
        expiry = json.loads(row["summary_json"]).get("expires_at")
        if expiry is not None:
            try:
                if _time(expiry) <= now:
                    failures.append("expired")
            except ValueError:
                gaps.append("invalid_expiry")
        if row["availability"] != "hosted_available":
            gaps.append("content_unavailable")
        elif not re.fullmatch("[0-9a-f]{64}", digest):
            failures.append("invalid_digest")
        else:
            path = store_root / digest[:2] / digest
            try:
                if path.resolve() != path.absolute() or not path.is_file():
                    failures.append("missing_or_unsafe_blob")
                elif file_sha256(path) != digest:
                    failures.append("content_changed")
            except OSError:
                gaps.append("read_error")
        checks[key] = dict(uri=uri, status="fail" if failures else "unknown" if gaps else "pass",
                           newer_visible_version=newer, reasons=failures + gaps)
    return checks


def _compare(expected, actual):
    if expected is None or actual is None or expected == "" or actual == "":
        return "unknown"
    return "pass" if type(expected) is type(actual) and expected == actual else "fail"


def audit_run(ledger, manifest, observed=None, metric_name=None, *, observation_digest=None):
    decl = _declaration(_object(manifest))
    for key in ("plan_id", "batch_id", "dataset_ref", "protocol_ref", "config_version"):
        value = decl[key]
        if value is None and key not in ("plan_id", "batch_id"):
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Invalid declaration: " + key)
    report = ledger.check_run_refs(decl["plan_id"], decl["dataset_ref"], decl["protocol_ref"], metric_name)
    now = _time(report["checked_at"])
    checks = report["checks"]
    report.update(scope="runtime_comparison", batch_id=decl["batch_id"], overrides=[])
    refs = decl["evidence_uris"]
    if not isinstance(manifest.get("artifacts", []), list):
        raise ValueError("Invalid artifacts")
    if not isinstance(refs, list):
        raise ValueError("Expected evidence list")
    with ledger._tx() as conn:
        row = conn.execute("SELECT summary_json FROM batches WHERE batch_id=? AND plan_id=?",
                           (decl["batch_id"], decl["plan_id"])).fetchone()
    registered = []
    if row:
        registered = json.loads(row[0]).get("evidence_uris", [])
        if not isinstance(registered, list):
            raise ValueError("Invalid registered evidence list")
        refs = refs + [ref for ref in registered if ref not in refs]
    if manifest.get("artifacts"):
        if not row:
            checks["artifacts"] = dict(status="unknown", reason="not_registered")
        elif len(registered) < len(manifest["artifacts"]):
            checks["artifacts"] = dict(status="unknown", reason="incomplete_registration")
    if not refs:
        checks["evidence"] = dict(status="not_applicable")
    if row and not registered and observation_digest:
        checks["registered_observation"] = dict(status="unknown", reason="no_registered_artifacts")
    checks.update(_evidence(ledger, refs, now, registered, observation_digest))
    if ledger.get_ledger_seq() != report["ledger_seq"]:
        checks["snapshot"] = dict(status="unknown", reason="ledger_changed_retry")
    if observed is None:
        checks["runtime"] = dict(status="unknown", reason="no_observation")
        return report
    if _object(observed).get("schema") != "rl-runtime-1":
        raise ValueError("Unsupported observation schema")
    if observed.get("declaration_sha256") != canonical_sha256(decl):
        checks["runtime"] = dict(status="fail", reason="different_declaration")
        return report
    if not observed.get("captured_at"):
        checks["runtime"] = dict(status="unknown", reason="no_capture_time")
        return report
    captured = _time(observed.get("captured_at"))
    report["captured_at"] = captured.isoformat()
    checks["runtime"] = dict(status="fail" if captured > now else "pass",
                             source="process_observation", reason="future_timestamp" if captured > now else "bound")
    refs = _object(observed.get("refs", {}))
    for field in ("dataset_ref", "protocol_ref"):
        expected = _fingerprints({field: decl[field]})[field]
        checks["runtime:" + field] = dict(status=_compare(expected, refs.get(field)))
    initial = _fingerprints(decl["parameters"])
    actual = _object(observed.get("parameters", {}))
    stages = observed.get("stages", [])
    if not isinstance(stages, list):
        raise ValueError("Expected ordered stages")
    previous = initial
    for step in [*stages, {"source": "effective", "parameters": actual}]:
        values = _object(_object(step).get("parameters"))
        source = step.get("source")
        if not isinstance(source, str) or not re.fullmatch(r"[\w.-]{1,64}", source):
            raise ValueError("Use a short public stage label")
        changed = sorted(k for k in previous.keys() | values.keys() if previous.get(k) != values.get(k))
        if changed:
            report["overrides"].append(dict(source=source, fields=changed))
        previous = values
    if not initial:
        checks["parameters"] = dict(status="unknown", reason="no_declared_parameters")
    for key in sorted(initial.keys() | actual.keys()):
        checks["param:" + key] = dict(status=_compare(initial.get(key), actual.get(key)))
    env = _object(observed.get("environment", {}))
    if not decl["expected_environment"]:
        checks["environment"] = dict(status="unknown", reason="no_baseline")
    for key, value in decl["expected_environment"].items():
        checks["env:" + key] = dict(status=_compare(value, env.get(key)))
    return report
