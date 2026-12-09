"""Role-based credential generation and local storage for MCP trust boundaries."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from .errors import LedgerError

ROLES = ("agent", "blind_reviewer", "evaluator", "human_approver")


def auth_file_path(root: Path) -> Path:
    return Path(root).resolve() / ".research-lab" / "auth_tokens.json"


def init_auth_tokens(root: Path, *, overwrite: bool = False) -> dict[str, str]:
    """Generate cryptographically strong per-role tokens and store them outside Git."""
    root = Path(root).resolve()
    target = auth_file_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not overwrite:
        return json.loads(target.read_text(encoding="utf-8"))

    tokens = {role: f"rl_{role}_{secrets.token_urlsafe(24)}" for role in ROLES}
    target.write_text(json.dumps(tokens, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass

    # Ensure auth_tokens.json is gitignored
    gitignore = root / ".gitignore"
    entry = ".research-lab/auth_tokens.json"
    existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
    if entry not in existing:
        prefix = existing.rstrip("\n") + ("\n" if existing.strip() else "")
        gitignore.write_text(f"{prefix}{entry}\n", encoding="utf-8")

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
