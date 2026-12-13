"""Role-based credential generation, HMAC approval receipt signing, and local storage for MCP trust boundaries."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path
from typing import Any

from .errors import LedgerError
from .hashing import canonical_json

ROLES = ("agent", "blind_reviewer", "evaluator", "human_approver")

TRUSTED_APPROVAL_SOURCES: frozenset[str] = frozenset(
    {
        "local_cli",
        "local_tui",
        "local_gui",
        "local_tui_edited",
        "mcp_human_approver_channel",
        "git_signed_approval",
    }
)


def auth_file_path(root: Path) -> Path:
    return Path(root).resolve() / ".research-lab" / "auth_tokens.json"


def approval_secret_path(root: Path) -> Path:
    return Path(root).resolve() / ".research-lab" / "approval_secret.key"


def _ensure_gitignored(root: Path, entries: list[str]) -> None:
    gitignore = Path(root).resolve() / ".gitignore"
    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    existing_lines = {ln.strip() for ln in existing.splitlines()}
    missing = [e for e in entries if e not in existing_lines]
    if missing:
        prefix = existing.rstrip("\n") + ("\n" if existing.strip() else "")
        gitignore.write_text(prefix + "\n".join(missing) + "\n", encoding="utf-8")


def get_or_create_approval_secret(root: Path, *, overwrite: bool = False) -> str:
    """Return project-local HMAC signing secret for approval receipts (stored outside Git)."""
    env_secret = os.environ.get("RESEARCH_LEDGER_APPROVAL_SECRET", "").strip()
    if env_secret and not overwrite:
        return env_secret

    root = Path(root).resolve()
    target = approval_secret_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not overwrite:
        existing = target.read_text(encoding="utf-8").strip()
        if existing:
            return existing

    secret = f"rlsig_{secrets.token_urlsafe(32)}"
    target.write_text(secret + "\n", encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    _ensure_gitignored(root, [".research-lab/approval_secret.key"])
    return secret


def load_approval_secret(root: Path) -> str | None:
    """Load existing approval signing secret without creating one."""
    env_secret = os.environ.get("RESEARCH_LEDGER_APPROVAL_SECRET", "").strip()
    if env_secret:
        return env_secret
    target = approval_secret_path(root)
    if not target.exists():
        return None
    val = target.read_text(encoding="utf-8").strip()
    return val or None


def _receipt_signing_core(receipt: dict[str, Any]) -> dict[str, Any]:
    return {
        "receipt_id": str(receipt.get("receipt_id", "")),
        "proposal_id": receipt.get("proposal_id"),
        "proposal_revision": receipt.get("proposal_revision"),
        "content_sha256": str(receipt.get("content_sha256", "")),
        "grant_scope": str(receipt.get("grant_scope", "")),
        "approver_id": str(receipt.get("approver_id", "")),
        "approved_at": str(receipt.get("approved_at", "")),
        "verification_source": str(receipt.get("verification_source", "")),
    }


def sign_approval_receipt(receipt: dict[str, Any], secret: str) -> str:
    """Compute server-verifiable HMAC-SHA256 signature binding all receipt fields."""
    msg = canonical_json(_receipt_signing_core(receipt)).encode("utf-8")
    mac = hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return f"hmac-sha256:{mac}"


def verify_approval_receipt_signature(receipt: dict[str, Any], secret: str) -> bool:
    """Constant-time verification of an HMAC-SHA256 signed approval receipt."""
    sig = receipt.get("signature")
    if not isinstance(sig, str) or not sig.startswith("hmac-sha256:"):
        return False
    expected = sign_approval_receipt(receipt, secret)
    return hmac.compare_digest(sig, expected)


def init_auth_tokens(root: Path, *, overwrite: bool = False) -> dict[str, str]:
    """Generate cryptographically strong per-role tokens and approval signing secret outside Git."""
    root = Path(root).resolve()
    target = auth_file_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    get_or_create_approval_secret(root, overwrite=overwrite)
    if target.exists() and not overwrite:
        return json.loads(target.read_text(encoding="utf-8"))

    tokens = {role: f"rl_{role}_{secrets.token_urlsafe(24)}" for role in ROLES}
    target.write_text(json.dumps(tokens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass

    _ensure_gitignored(root, [".research-lab/auth_tokens.json", ".research-lab/approval_secret.key"])
    return tokens


def load_auth_tokens(root: Path) -> dict[str, str]:
    """Load role -> token mapping from .research-lab/auth_tokens.json."""
    target = auth_file_path(root)
    if not target.exists():
        raise LedgerError(
            f"未找到角色凭据文件 {target}，请先执行 `lab --root <dir> auth init`"
        )
    return json.loads(target.read_text(encoding="utf-8"))


def load_token_to_role_map(root: Path) -> dict[str, str]:
    """Invert {role: token} -> {token: role} for MCP server authentication."""
    target = auth_file_path(root)
    if not target.exists():
        return {}
    raw = json.loads(target.read_text(encoding="utf-8"))
    return {tok: role for role, tok in raw.items() if role in ROLES and isinstance(tok, str) and tok}
