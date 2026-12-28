"""Read-only installation diagnostics. Only check_update contacts the official release endpoint."""

import json
import http.client
import re
import subprocess
import sys
import tomllib
import urllib.request
from importlib import metadata
from pathlib import Path

VERSION = "0.8.0"
PLUGIN_VERSION = VERSION.replace(".dev", "-dev.")
REPO = "W1413580489/research-ledger"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
WEB = f"https://github.com/{REPO}/releases"
PACKAGE = Path(__file__).resolve().parent
TEMPLATES = PACKAGE / "data/templates"
SKILLS = {
    "research-ledger": "SKILL.md",
    "research-review": "research-review.md",
    "field-notes": "field-notes.md",
}


def _revision(root):
    if not (root / ".git").exists():
        return None

    def git(*args):
        return subprocess.check_output(
            ["git", "--no-optional-locks", "-C", str(root), *args],
            stderr=subprocess.DEVNULL,
            timeout=4,
            text=True,
            encoding="utf8",
        ).strip()

    try:
        return {
            "head": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--", "src", "plugins", "pyproject.toml")),
        }
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return "unknown"


def _skill(path, template):
    try:
        body = path.read_text(encoding="utf-8-sig")
        match = re.search(r"(?m)^<!-- research-ledger-version: ([\w.-]+) -->$", body)
        return {
            "version": match[1] if match else "unknown",
            "matches_template": body == template.read_text(encoding="utf8"),
        }
    except (OSError, UnicodeError):
        return {"version": "unreadable", "matches_template": False}


def version_info(*, redact=False):
    from .mcp_server import PROTOCOL_VERSION
    from .vocab import DEFAULT_VOCAB

    root = PACKAGE.parent.parent
    source = PACKAGE.parent.name == "src" and (root / "pyproject.toml").is_file()
    try:
        installed = metadata.version("research-ledger")
    except metadata.PackageNotFoundError:
        installed = None
    info = dict(
        runtime=VERSION,
        installed=installed,
        metadata_versions=sorted({d.version for d in metadata.distributions(name="research-ledger") if d.version}),
        python=sys.version.split()[0],
        layout="source" if source else "package",
        git=_revision(root) if source else None,
        local_mcp=VERSION,
        protocol=PROTOCOL_VERSION,
        schema=DEFAULT_VOCAB.version,
        plugin_template=PLUGIN_VERSION,
        remote_service="unknown",
        skills={k: _skill(TEMPLATES / f, TEMPLATES / f)["version"] for k, f in SKILLS.items()},
    )
    if not redact:
        info.update(module=str(PACKAGE), interpreter=sys.executable)
    return info


def _load(path):
    raw = path.read_text(encoding="utf-8-sig")
    obj = tomllib.loads(raw) if path.suffix.lower() == ".toml" else json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError()
    return obj


def doctor(configs=None, skills_dir=None, plugins=None, service_report=None):
    info = version_info(redact=True)
    issues = []
    if len(info["metadata_versions"]) > 1:
        issues.append("conflicting_metadata")
    if info["installed"] != VERSION:
        issues.append("metadata_mismatch" if info["installed"] else "metadata_missing")
    if info["layout"] == "source":
        try:
            if _load(PACKAGE.parent.parent / "pyproject.toml")["project"]["version"] != VERSION:
                issues.append("source_version_mismatch")
        except (OSError, ValueError, KeyError, TypeError):
            issues.append("source_metadata_unreadable")
    home = Path.home() / ".codex"
    copies = {}
    for name, file in SKILLS.items():
        if info["skills"][name] != VERSION:
            issues.append("template_version:" + name)
        folder = (skills_dir or home / "skills") / name
        if (folder / "SKILL.md").exists() or (skills_dir and name == "research-ledger"):
            item = _skill(folder / "SKILL.md", TEMPLATES / file)
            if name == "research-ledger":
                item["references_match"] = all(
                    _skill(folder / "references" / p.name, p)["matches_template"]
                    for p in (TEMPLATES / "references").glob("*.md")
                )
            copies[name] = item
            if not item["matches_template"] or not item.get("references_match", True):
                issues.append("skill_differs:" + name)
    versions = []
    for path in plugins or []:
        try:
            v = _load(path)["version"]
            versions.append(
                v if isinstance(v, str) and re.fullmatch(r"\d+\.\d+\.\d+(?:-dev\.\d+)?", v) else "unknown"
            )
            if v != PLUGIN_VERSION:
                issues.append("plugin_mismatch")
        except (OSError, ValueError, KeyError):
            issues.append("plugin_unreadable")
    entries, seen = [], set()
    default = home / "config.toml"
    for path in configs or ([default] if default.exists() else []):
        try:
            doc = _load(path)
            servers = doc.get("mcp_servers", doc.get("mcpServers", {}))
            if not isinstance(servers, dict):
                raise ValueError()
            for name, cfg in servers.items():
                if not isinstance(cfg, dict) or cfg.get("enabled") is False or cfg.get("disabled") is True:
                    continue
                args = cfg.get("args", [])
                cmd = str(cfg.get("command", ""))
                if (
                    "research-ledger" not in name.lower()
                    and "research-ledger-mcp" not in cmd
                    and "research_ledger.mcp_server" not in str(args)
                ):
                    continue
                if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                    raise ValueError()
                url = cfg.get("url") or cfg.get("serverUrl") or cfg.get("httpUrl")
                key = ("remote", str(url)) if url else ("local", cmd, tuple(args))
                if key in seen:
                    issues.append("duplicate_registration")
                seen.add(key)
                if url:
                    entries.append({"transport": "remote", "review": "unknown"})
                    continue
                flags = " ".join(args).replace("--mode=", "--mode ").split()
                review = "--with-review" in flags or "review-only" in flags
                entries.append({"transport": "stdio", "review": review})
                if "full" in flags and skills_dir:
                    for skill in ("field-notes", "research-review"):
                        if (skill == "field-notes" or review) and skill not in copies:
                            issues.append("skill_differs:" + skill)
        except (OSError, ValueError):
            issues.append("configuration_unreadable")
    if not entries:
        issues.append("no_registration_found")
    if not service_report and any(entry["transport"] == "remote" for entry in entries):
        issues.append("remote_capabilities_unknown")
    if service_report:
        try:
            data = _load(service_report)
            server = data["initialize"]["result"]["serverInfo"]
            if server["name"] != "research-ledger-mcp":
                raise ValueError()
            version = server["version"]
            if not re.fullmatch(r"\d+\.\d+\.\d+(?:\.dev\d+)?", version):
                raise ValueError()
            info["remote_service"] = version
            if version != VERSION:
                issues.append("service_version_differs")
            tools = data["tools/list"]["result"]["tools"]
            fields = next(
                (t["inputSchema"]["properties"] for t in tools if t["name"] == "review_timeline"), {}
            )
            for flag in ("grouped", "navigation", "history_preview", "handoff"):
                if flag not in fields and (not tools or fields or any(e["review"] is not False for e in entries)):
                    issues.append("missing_capability:" + flag)
        except (KeyError, TypeError, OSError, ValueError):
            issues.append("service_report_unreadable")
    return dict(
        status="review" if issues else "ok",
        offline=True,
        version=info,
        registrations=entries,
        local_skills=copies,
        plugin_versions=versions,
        issues=sorted(set(issues)),
    )


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def check_update():
    result = dict(current=VERSION, status="unknown", releases=WEB, installed_automatically=False)
    try:
        request = urllib.request.Request(
            API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "research-ledger/" + VERSION},
        )
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=5) as response:
            if response.status != 200 or response.geturl() != API:
                return result
            raw = response.read(1048577)
            if len(raw) > 1048576:
                return result
            doc = json.loads(raw)
        tag = doc["tag_name"]
        url = WEB + "/tag/" + tag
        if (
            not re.fullmatch(r"v\d+\.\d+\.\d+", tag)
            or doc["html_url"] != url
            or doc["draft"] is not False
            or doc["prerelease"] is not False
        ):
            return result
        stable = tuple(map(int, tag[1:].split(".")))
        current = tuple(map(int, VERSION.split(".dev")[0].split(".")))
        newer = stable > current or (stable == current and ".dev" in VERSION)
        status = "available" if newer else "current" if VERSION == tag[1:] else "ahead_of_stable"
        body = doc.get("body")
        if isinstance(body, str) and body.strip():
            result["untrusted_release_excerpt"] = " ".join(body.split())[:480]
        result.update(
            status=status,
            latest=tag[1:],
            changes=url,
            compatibility="unknown",
            guidance="Check release notes and Python requirements. Back up program, config and skills. "
            "Upgrade the serving environment, compare skill copies, restart and verify the archive UUID. "
            "Roll back program and config only.",
        )
    except (OSError, ValueError, KeyError, TypeError, RecursionError, http.client.HTTPException):
        pass
    return result
