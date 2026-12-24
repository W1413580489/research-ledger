"""Zero-subprocess, zero-dependency, content-addressed environment snapshot for reconcile."""

from __future__ import annotations

import platform
import re
from pathlib import Path
from typing import Any

from .hashing import canonical_sha256, file_sha256

ENVIRONMENT_SCHEMA_VERSION = 1
MAX_PACKAGES = 2000

LOCKFILE_NAMES = (
    "uv.lock",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "environment.yml",
    "environment.yaml",
    "renv.lock",
)


def _read_text_safe(path: Path, max_bytes: int = 256 * 1024) -> str | None:
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _python_version_from_pyvenv_cfg(content: str) -> str | None:
    for line in content.splitlines():
        m = re.match(r"^\s*(?:version_info|version)\s*=\s*(\S+)", line)
        if m:
            return m.group(1)
    return None


def _parse_dist_info_name(dir_name: str) -> tuple[str, str] | None:
    if not dir_name.endswith(".dist-info"):
        return None
    stem = dir_name[: -len(".dist-info")]
    dash = stem.find("-")
    if dash <= 0 or dash == len(stem) - 1:
        return None
    return stem[:dash].lower(), stem[dash + 1 :]


def _site_packages_dirs(venv_dir: Path) -> list[Path]:
    dirs: list[Path] = []
    win_site = venv_dir / "Lib" / "site-packages"
    if win_site.is_dir():
        dirs.append(win_site)
    lib_dir = venv_dir / "lib"
    if lib_dir.is_dir():
        try:
            for child in sorted(lib_dir.iterdir()):
                if child.is_dir() and re.match(r"^python\d", child.name):
                    site = child / "site-packages"
                    if site.is_dir():
                        dirs.append(site)
        except OSError:
            pass
    return dirs


def _list_venv_packages(venv_dir: Path) -> tuple[list[dict[str, str]], int]:
    found: dict[str, str] = {}
    total = 0
    for site in _site_packages_dirs(venv_dir):
        try:
            entries = sorted(site.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir() or not entry.name.endswith(".dist-info"):
                continue
            total += 1
            parsed = _parse_dist_info_name(entry.name)
            if not parsed:
                continue
            name, ver = parsed
            if len(found) < MAX_PACKAGES:
                found[name] = ver
    packages = [{"name": k, "version": v} for k, v in sorted(found.items())]
    return packages, max(0, total - len(packages))


def _capture_python(workspace_root: Path) -> dict[str, Any]:
    venv_dir = workspace_root / ".venv"
    cfg_text = _read_text_safe(venv_dir / "pyvenv.cfg")
    if cfg_text is not None:
        packages, truncated = _list_venv_packages(venv_dir)
        py_info: dict[str, Any] = {
            "version": _python_version_from_pyvenv_cfg(cfg_text) or platform.python_version(),
            "source": "venv",
            "packages": packages,
        }
        if truncated > 0:
            py_info["packages_truncated"] = truncated
        return py_info
    return {
        "version": platform.python_version(),
        "source": "runtime",
        "packages": [],
    }


def _capture_git_head(workspace_root: Path) -> dict[str, str] | None:
    git_dir = workspace_root / ".git"
    if not git_dir.is_dir():
        return None
    head_text = _read_text_safe(git_dir / "HEAD", max_bytes=4096)
    if not head_text:
        return None
    head_line = head_text.strip()
    if head_line.startswith("ref:"):
        ref_rel = head_line[len("ref:") :].strip()
        ref_file = git_dir / Path(ref_rel)
        ref_val = _read_text_safe(ref_file, max_bytes=1024)
        if ref_val and re.fullmatch(r"[0-9a-fA-F]{40,64}", ref_val.strip()):
            return {"head": ref_val.strip().lower(), "ref": ref_rel}
        packed = _read_text_safe(git_dir / "packed-refs", max_bytes=512 * 1024)
        if packed:
            for line in packed.splitlines():
                s = line.strip()
                if not s or s.startswith(("#", "^")):
                    continue
                parts = s.split(" ", 1)
                if len(parts) == 2 and parts[1].strip() == ref_rel and re.fullmatch(r"[0-9a-fA-F]{40,64}", parts[0]):
                    return {"head": parts[0].lower(), "ref": ref_rel}
        return None
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", head_line):
        return {"head": head_line.lower()}
    return None


def capture_environment_snapshot(workspace_root: Path) -> dict[str, Any]:
    """Capture a deterministic, host-path-free environment snapshot without spawning subprocesses."""
    root = Path(workspace_root).resolve()
    lockfiles: list[dict[str, str]] = []
    for name in LOCKFILE_NAMES:
        candidate = root / name
        if candidate.is_file() and not candidate.is_symlink():
            try:
                lockfiles.append({"path": name, "sha256": file_sha256(candidate)})
            except OSError:
                continue

    core_payload: dict[str, Any] = {
        "schema_version": ENVIRONMENT_SCHEMA_VERSION,
        "os": {
            "platform": platform.system(),
            "release": platform.release(),
            "arch": platform.machine(),
        },
        "python": _capture_python(root),
        "lockfiles": lockfiles,
    }
    git_info = _capture_git_head(root)
    if git_info:
        core_payload["git"] = git_info

    env_sha = canonical_sha256(core_payload)
    return {
        "env_id": f"env-{env_sha[:12]}",
        "sha256": env_sha,
        **core_payload,
    }


def compact_environment_summary(snapshot: dict[str, Any], *, evidence_uri: str | None = None) -> dict[str, Any]:
    """Produce a tiny, token-friendly summary suitable for batch.summary['environment_snapshot']."""
    py = snapshot.get("python") or {}
    out: dict[str, Any] = {
        "env_id": snapshot["env_id"],
        "python_version": py.get("version"),
        "python_source": py.get("source"),
        "package_count": len(py.get("packages") or []),
    }
    if snapshot.get("git"):
        out["git_head"] = str(snapshot["git"].get("head", ""))[:12]
    if snapshot.get("lockfiles"):
        out["lockfiles"] = {lf["path"]: lf["sha256"][:12] for lf in snapshot["lockfiles"]}
    if evidence_uri:
        out["evidence_uri"] = evidence_uri
    return out
