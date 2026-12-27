"""Offline schema regression. Optional RL_SCHEMA_BASELINE points at the previous mcp_server.py."""
import importlib.util
import json
import os
import sys

import pytest

from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project
from research_ledger.vocab import DEFAULT_VOCAB


@pytest.mark.parametrize("profile", ["unbound", "academic-research", "personal-dev"])
def test_enum_hints(tmp_path, profile):
    ledger = None if profile == "unbound" else init_project(
        tmp_path / "archive", project_name="Demo", objective_summary="Check", plan_summary="Test",
        profile_name=profile, lang="zh")
    options = dict(mode="core", bindings_dir=tmp_path / "bindings", lang="zh",
                   binding_mode="explicit" if ledger is None else "auto")
    tools = LedgerMCPServer(ledger, **options).tool_definitions()
    domains = {("upload_evidence", "visibility"): "evidence_visibility",
               ("record_batch", "execution_status"): "execution_status",
               ("record_batch", "verification_status"): "verification_status",
               ("propose_gated_change", "event_type"): "gated_event_type"}
    fields = {}
    for tool in tools:
        for name, field in tool["inputSchema"].get("properties", {}).items():
            key = (tool["name"], name)
            if key not in domains:
                continue
            domain = domains[key]
            assert field["enum"] == DEFAULT_VOCAB.allowed_values(domain)
            labels = [DEFAULT_VOCAB.bilingual_label(domain, v) for v in field["enum"]]
            assert field["description"] == "Enum order: " + " | ".join(labels)
            fields[key] = field
    assert fields.keys() == domains.keys()
    if not os.getenv("RL_SCHEMA_BASELINE"):
        return
    import tiktoken
    spec = importlib.util.spec_from_file_location("research_ledger._before", os.environ["RL_SCHEMA_BASELINE"])
    old = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = old
    spec.loader.exec_module(old)
    baseline = old.LedgerMCPServer(ledger, **options).tool_definitions()
    tok = tiktoken.get_encoding("o200k_base")
    sizes = [len(tok.encode_ordinary(json.dumps(t, ensure_ascii=False, separators=(",", ":"))))
             for t in (baseline, tools)]
    print(profile, "core definitions", len(tools), "o200k_base", *sizes)
    for key, field in fields.items():
        field["description"] = " | ".join(DEFAULT_VOCAB.bilingual_options(domains[key]))
    assert tools == baseline
    assert sizes[1] < sizes[0]
