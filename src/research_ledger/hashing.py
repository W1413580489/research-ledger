"""Canonical JSON hashing, content digests, secret scanning, and path hygiene guards."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .errors import EvidenceSecurityError

# Patterns that must never leak into hosted evidence
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI/DeepSeek/Anthropic style API key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key PEM block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("Bearer authorization header", re.compile(r"(?i)authorization[\"']?\s*[:=]\s*[\"']?bearer\s+[A-Za-z0-9._-]{12,}")),
    ("Explicit API_KEY assignment", re.compile(r"(?i)(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{12,}")),
)

_BLOCKED_FILENAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "credentials.json"}

# Local absolute path patterns banned from core docs and exported review packs
_ABSOLUTE_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"file:///[A-Za-z]:/"),
    re.compile(r"(?<![A-Za-z0-9:/])[A-Za-z]:[\\/][^\s)\"']+"),
    re.compile(r"(?<![A-Za-z0-9:/])/(?:Users|home|root)/[^\s)\"']+"),
)


def canonical_json(obj: Any) -> str:
    """Deterministic UTF-8 canonical JSON representation."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_sha256(obj: Any) -> str:
    """Compute SHA-256 hex digest of canonical JSON."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def proposal_content_sha256(
    *,
    event_type: str,
    title: str,
    grant_scope: str,
    payload: dict[str, Any],
) -> str:
    """Content digest bound to approval receipts (excludes display timestamps)."""
    core = {
        "event_type": event_type,
        "title": title,
        "grant_scope": grant_scope,
        "payload": payload,
    }
    return canonical_sha256(core)


def compute_dict_diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Field-level diff between two dictionaries for PROPOSAL_STALE display."""
    diff: dict[str, dict[str, Any]] = {}
    keys = sorted(set(old.keys()) | set(new.keys()))
    for k in keys:
        ov = old.get(k)
        nv = new.get(k)
        if ov != nv:
            diff[k] = {"approved": ov, "current": nv}
    return diff


def scan_for_secrets(filename: str, content: bytes) -> list[str]:
    """Detect blocked secret filenames or credential patterns inside evidence content."""
    findings: list[str] = []
    lower_name = Path(filename).name.lower()
    if lower_name in _BLOCKED_FILENAMES or lower_name.startswith(".env."):
        findings.append(f"Blocked secret filename: {filename}")
    try:
        text = content.decode("utf-8", errors="ignore")
    except Exception:
        return findings
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            findings.append(f"Detected potential secret: {label}")
    return findings


def scan_file_for_secrets(path: Path, filename: str | None = None, *, chunk_size: int = 1024 * 1024) -> list[str]:
    """Stream-scan a file of arbitrary size (including >20MB pushes) for secret filenames/patterns."""
    findings: list[str] = []
    check_name = filename or path.name
    lower_name = Path(check_name).name.lower()
    if lower_name in _BLOCKED_FILENAMES or lower_name.startswith(".env."):
        findings.append(f"Blocked secret filename: {check_name}")

    seen_labels: set[str] = set()
    overlap = b""
    overlap_len = 1024
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            window = overlap + chunk
            text = window.decode("utf-8", errors="ignore")
            for label, pattern in _SECRET_PATTERNS:
                if label not in seen_labels and pattern.search(text):
                    seen_labels.add(label)
                    findings.append(f"Detected potential secret: {label}")
            overlap = chunk[-overlap_len:] if len(chunk) > overlap_len else chunk
    return findings


def find_absolute_paths(text: str) -> list[str]:
    """Return any forbidden host-specific absolute paths in markdown/metadata text."""
    hits: list[str] = []
    for pat in _ABSOLUTE_PATH_PATTERNS:
        for m in pat.finditer(text):
            hits.append(m.group(0))
    return sorted(set(hits))


def ensure_within_root(root: Path, candidate: Path) -> Path:
    """Resolve candidate and verify it does not escape root (anti path-traversal)."""
    resolved_root = root.resolve()
    resolved_cand = candidate.resolve()
    try:
        resolved_cand.relative_to(resolved_root)
    except ValueError as exc:
        raise EvidenceSecurityError(
            f"Path traversal blocked: {candidate} escapes root {resolved_root}"
        ) from exc
    return resolved_cand
