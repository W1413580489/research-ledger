import io
import json
import shutil

import pytest

from research_ledger import versions as v
from research_ledger.cli import main
from research_ledger.mcp_server import LedgerMCPServer
from research_ledger.project import init_project


def test_offline_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(v.urllib.request, "build_opener", lambda *_: pytest.fail("network"))
    monkeypatch.setattr(v.metadata, "version", lambda _: "0.4.0")
    from types import SimpleNamespace

    monkeypatch.setattr(v.metadata, "distributions", lambda **kwargs: [
        SimpleNamespace(version=x) for x in ("0.4.0", v.VERSION)
    ])
    path = tmp_path / "nonexistent"
    for command in ("version", "doctor"):
        assert main(["--root", str(path), command]) == 0
        result = json.loads(capsys.readouterr().out)
        assert not path.exists()
        if command == "version":
            assert result["runtime"] == v.VERSION and set(result["skills"].values()) == {v.VERSION}
        else:
            assert "conflicting_metadata" in result["issues"]
            assert "metadata_mismatch" in result["issues"] and "module" not in result["version"]


def test_local_copies_and_remote_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(v.metadata, "version", lambda _: v.VERSION)
    monkeypatch.setattr(v.metadata, "distributions", lambda **kwargs: [])
    ledger = init_project(
        tmp_path / "archive", project_name="Test", objective_summary="Test", plan_summary="Test"
    )
    before = ledger.fetch_all_state()
    server = LedgerMCPServer(ledger, mode="review-only")
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                m: server.handle_jsonrpc({"jsonrpc": "2.0", "method": m, "id": i, "params": {}})
                for i, m in enumerate(("initialize", "tools/list"), 1)
            }
        ),
        encoding="utf8",
    )
    config = tmp_path / "config.toml"
    config.write_text('[mcp_servers.research-ledger]\nurl="https://private.example/token"\n')
    for name, template in v.SKILLS.items():
        folder = tmp_path / name
        folder.mkdir()
        shutil.copyfile(v.TEMPLATES / template, folder / "SKILL.md")
    shutil.copytree(v.TEMPLATES / "references", tmp_path / "research-ledger/references")
    plugin = tmp_path / "plugin.json"
    plugin.write_text(json.dumps({"version": v.PLUGIN_VERSION}))
    first = v.doctor([config], tmp_path, [plugin], report)
    assert first["status"] == "ok" and first["version"]["remote_service"] == v.VERSION
    report.write_text(
        json.dumps(
            {
                "initialize": {
                    "result": {"serverInfo": {"name": "research-ledger-mcp", "version": "2.1.0"}}
                },
                "tools/list": {"result": {"tools": []}},
            }
        )
    )
    plugin.write_text('{"version":"0.4.2"}')
    skill = tmp_path / "research-ledger/SKILL.md"
    skill.write_text("private customized skill")
    result = v.doctor([config, config], tmp_path, [plugin], report)
    assert {
        "service_version_differs",
        "missing_capability:handoff",
        "duplicate_registration",
        "plugin_mismatch",
        "skill_differs:research-ledger",
    } <= set(result["issues"])
    assert "private" not in json.dumps(result) and skill.read_text() == "private customized skill"
    assert before == ledger.fetch_all_state()


@pytest.mark.parametrize(
    "tag,status",
    [
        ("v" + v.VERSION, "current"),
        ("v0.7.1", "available"),
        ("v0.5.0", "ahead_of_stable"),
        ("v0.5.0-beta", "unknown"),
        ("bad", "unknown"),
        ("offline", "unknown"),
    ],
)
def test_release_source(monkeypatch, tag, status):
    class Fake:
        def open(self, request, timeout):
            assert request.full_url == v.API and timeout == 5
            if tag == "offline":
                raise TimeoutError()
            url = v.WEB + "/tag/" + tag
            reply = io.BytesIO(
                json.dumps(dict(tag_name=tag, html_url=url, draft=False, prerelease=False)).encode()
            )
            reply.status = 200
            reply.geturl = lambda: v.API if tag != "bad" else "https://other.invalid"
            return reply

    monkeypatch.setattr(v.urllib.request, "build_opener", lambda *_: Fake())
    assert v.check_update()["status"] == status
