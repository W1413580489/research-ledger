"""Scoped review package exporter with zero broken links & zero absolute paths guarantee."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .errors import ConflictBlockedError, LedgerError
from .hashing import file_sha256, find_absolute_paths
from .project import sync_append_only_projections

_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _conflict_in_scope(
    conflict: dict[str, Any],
    *,
    scope_pools: set[str] | None,
    scope_batches: set[str] | None,
    claims_by_id: dict[str, dict[str, Any]],
) -> bool:
    if scope_pools is None and scope_batches is None:
        return True
    target_id = str(conflict["target_id"])
    scope_key = str(conflict["scope_key"])
    if conflict["target_type"] == "claim" and target_id in claims_by_id:
        clm = claims_by_id[target_id]
        if scope_pools is not None and clm["pool_id"] in scope_pools:
            return True
        if scope_batches is not None and clm["batch_id"] in scope_batches:
            return True
        return False
    # Fallback substring check on scope_key
    if scope_pools and any(p in scope_key for p in scope_pools):
        return True
    if scope_batches and any(b in scope_key for b in scope_batches):
        return True
    return False


def export_review_pack(
    ledger: ResearchLedger,
    output_dir: Path,
    *,
    scope_pools: list[str] | None = None,
    scope_batches: list[str] | None = None,
    mode: str = "formal",
) -> dict[str, Any]:
    """Export a self-contained review package validated strictly against the referenced scope.

    - Unrelated out-of-scope open conflicts NEVER block exporting this package.
    - In-scope open conflicts block `mode='formal'` (raising ConflictBlockedError),
      while `mode='review_with_conflicts'` exports with explicit dispute banner.
    - Guarantees zero absolute paths and zero broken relative markdown links.
    """
    if mode not in ("formal", "review_with_conflicts"):
        raise LedgerError(f"不支持的导出模式：{mode}（仅支持 formal / review_with_conflicts）")

    sync_append_only_projections(ledger)
    state = ledger.fetch_all_state()
    claims_by_id = {c["claim_id"]: c for c in state["claims"]}
    pools_set = set(scope_pools) if scope_pools is not None else None
    batches_set = set(scope_batches) if scope_batches is not None else None

    in_scope_conflicts = [
        c
        for c in state["conflicts"]
        if c["status"] == "open"
        and _conflict_in_scope(
            c,
            scope_pools=pools_set,
            scope_batches=batches_set,
            claims_by_id=claims_by_id,
        )
    ]

    if in_scope_conflicts and mode == "formal":
        raise ConflictBlockedError(
            f"引用范围内存在 {len(in_scope_conflicts)} 条待裁决冲突，禁止导出正式引用版审阅包"
            "（可改用 mode='review_with_conflicts' 导出带争议标注的复核包）",
            conflicts=in_scope_conflicts,
        )

    out = Path(output_dir).resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)

    # Copy core markdown docs + AGENTS.md
    copied_files: list[Path] = []
    for doc in ledger.profile.documents:
        src = ledger.root / doc.filename
        if src.exists():
            dst = out / doc.filename
            shutil.copy2(src, dst)
            copied_files.append(dst)

    agents_src = ledger.root / "AGENTS.md"
    if agents_src.exists():
        dst = out / "AGENTS.md"
        shutil.copy2(agents_src, dst)
        copied_files.append(dst)

    # Copy appendices and local relative evidence files
    for subdir in ("appendices", "evidence"):
        src_dir = ledger.root / subdir
        if src_dir.exists():
            for f in sorted(src_dir.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(ledger.root)
                    dst = out / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
                    copied_files.append(dst)

    # Inject explicit watermark banner in review_with_conflicts mode
    if mode == "review_with_conflicts" and in_scope_conflicts:
        readme_path = out / "README.md"
        if readme_path.exists():
            banner = (
                "> **[复核用审阅包 · 含待裁决争议]** 本导出包引用范围内包含 "
                f"{len(in_scope_conflicts)} 条未决冲突，仅用于外部评审与裁决，严禁直接作为论文定稿引用。\n\n"
            )
            readme_path.write_text(banner + readme_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Validate zero absolute paths and zero broken relative links across all exported markdown files
    abs_path_violations: list[dict[str, Any]] = []
    broken_links: list[dict[str, Any]] = []

    for md_file in sorted(out.rglob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        rel_md = md_file.relative_to(out).as_posix()
        abs_hits = find_absolute_paths(text)
        if abs_hits:
            abs_path_violations.append({"file": rel_md, "paths": abs_hits})
        for m in _MD_LINK_RE.finditer(text):
            target = m.group(1).strip()
            if target.startswith(("http://", "https://", "mailto:", "#", "ev://")):
                continue
            target_clean = target.split("#", 1)[0]
            if not target_clean:
                continue
            resolved = (md_file.parent / target_clean).resolve()
            if not resolved.exists():
                broken_links.append({"file": rel_md, "link": target})

    if abs_path_violations:
        shutil.rmtree(out)
        raise LedgerError(f"导出校验失败：检测到禁止的本机绝对路径：{abs_path_violations}")
    if broken_links:
        shutil.rmtree(out)
        raise LedgerError(f"导出校验失败：检测到断链：{broken_links}")

    manifest = {
        "schema_version": "2.1.0",
        "project_name": state["meta"].get("project_name", ""),
        "profile_name": ledger.profile.profile_name,
        "ledger_seq": state["meta"]["ledger_seq"],
        "export_mode": mode,
        "scope_pools": scope_pools,
        "scope_batches": scope_batches,
        "in_scope_conflicts": [c["conflict_id"] for c in in_scope_conflicts],
        "files": {
            f.relative_to(out).as_posix(): file_sha256(f)
            for f in sorted(out.rglob("*"))
            if f.is_file()
        },
    }
    manifest_path = out / "REVIEW_PACK_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "output_dir": str(out),
        "mode": mode,
        "ledger_seq": state["meta"]["ledger_seq"],
        "file_count": len(manifest["files"]),
        "in_scope_conflicts": len(in_scope_conflicts),
        "manifest_path": str(manifest_path),
    }
