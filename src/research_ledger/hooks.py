"""Early guardrail Git pre-commit hooks & CI merge-check (git_main_authority)."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

from .db import ResearchLedger
from .hashing import find_absolute_paths
from .render import INDEX_END, INDEX_START, verify_generated_signature


def _strip_07_generated_index(text: str) -> str:
    if INDEX_START in text and INDEX_END in text:
        return text[: text.index(INDEX_START)] + text[text.index(INDEX_END) + len(INDEX_END) :]
    return text


def check_append_only_preserved(old_text: str, new_text: str, *, is_doc07: bool = False) -> tuple[bool, str]:
    """Verify that existing non-empty lines of an append-only document were not deleted or mutated."""
    old_clean = _strip_07_generated_index(old_text) if is_doc07 else old_text
    new_clean = _strip_07_generated_index(new_text) if is_doc07 else new_text
    old_lines = [ln.rstrip() for ln in old_clean.splitlines() if ln.strip()]
    new_lines_set = {ln.rstrip() for ln in new_clean.splitlines() if ln.strip()}
    removed = [ln for ln in old_lines if ln not in new_lines_set]
    if removed:
        return False, f"只追加文档历史内容被删除或篡改（首处违规：{removed[0][:60]}）"
    return True, "ok"


def validate_working_changes(
    ledger: ResearchLedger,
    *,
    staged_paths: list[str],
    old_contents: dict[str, str],
    new_contents: dict[str, str],
) -> dict[str, Any]:
    """Validate staged changes against V2.1 document write rules & Git authority contracts.

    NOTE: Local pre-commit hooks serve as early mistake-prevention guardrails.
    The true hard enforcement boundary for Git mode is protected remote main branch CI merge-check.
    """
    violations: list[dict[str, str]] = []

    for rel_path in staged_paths:
        norm = rel_path.replace("\\", "/")

        # 1. Block committing .sqlite binary in git_main_authority mode
        if ledger.profile.authority_mode == "git_main_authority" and norm.endswith("ledger.sqlite"):
            violations.append(
                {
                    "file": norm,
                    "rule": "git_main_authority_no_sqlite",
                    "message": "git_main_authority 模式下禁止提交 ledger.sqlite 二进制文件（请仅提交 .research-lab/events/*.json）",
                }
            )
            continue

        new_text = new_contents.get(rel_path)
        if new_text is None:
            continue

        # 2. Ban absolute paths in markdown files
        if norm.endswith(".md"):
            abs_hits = find_absolute_paths(new_text)
            if abs_hits:
                violations.append(
                    {
                        "file": norm,
                        "rule": "no_absolute_paths",
                        "message": f"检测到禁止的本机绝对路径：{abs_hits[0]}",
                    }
                )

        doc = ledger.profile.doc_by_filename(Path(norm).name)
        if doc is None:
            continue

        # 3. Generated read-only views must carry a valid render checksum
        if doc.write_rule == "generated_readonly":
            ok, reason = verify_generated_signature(new_text)
            if not ok:
                violations.append(
                    {"file": norm, "rule": "generated_readonly", "message": reason}
                )

        # 4. Append-only documents must preserve existing historical lines
        elif doc.write_rule == "append_only" and rel_path in old_contents:
            ok, reason = check_append_only_preserved(
                old_contents[rel_path], new_text, is_doc07=(doc.id == "07")
            )
            if not ok:
                violations.append(
                    {"file": norm, "rule": "append_only", "message": reason}
                )

    return {"ok": len(violations) == 0, "violations": violations}


def run_ci_merge_check(ledger: ResearchLedger) -> dict[str, Any]:
    """Authoritative CI merge-check for git_main_authority main branch merges."""
    errors: list[str] = []
    warnings: list[str] = []

    if ledger.profile.authority_mode == "git_main_authority":
        event_files = sorted(ledger.events_dir.glob("*.json"))
        seen_ids: set[str] = set()
        seen_idem: set[str] = set()
        for ef in event_files:
            try:
                ev = json.loads(ef.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"事件文件 JSON 解析失败 {ef.name}: {exc}")
                continue
            if "ledger_seq" in ev:
                errors.append(f"Git 分支事件文件 {ef.name} 不得自带全局 ledger_seq（须由 main 合并定序）")
            eid = ev.get("event_id")
            idem = ev.get("idempotency_key")
            if not eid or not idem:
                errors.append(f"事件文件 {ef.name} 缺少 event_id 或 idempotency_key")
                continue
            if eid in seen_ids:
                errors.append(f"重复 event_id: {eid}")
            seen_ids.add(eid)
            if idem in seen_idem:
                warnings.append(f"重复 idempotency_key（重建时将自动幂等去重）: {idem}")
            seen_idem.add(idem)

        if not errors and event_files:
            # Verify deterministic rebuild succeeds cleanly (preferring Git main commit history when available)
            try:
                rebuild_info = ledger.rebuild_from_git_events()
                if rebuild_info.get("excluded_working_tree_events"):
                    warnings.append(
                        "工作区存在尚未合入 main 的事件文件（重建正式顺序时已隔离排除）："
                        + ", ".join(rebuild_info["excluded_working_tree_events"])
                    )
            except Exception as exc:
                errors.append(f"确定性重建 SQLite 失败: {exc}")

    # Verify all generated read-only docs have valid signatures and no absolute paths
    for doc in ledger.profile.documents:
        p = ledger.root / doc.filename
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8")
        abs_hits = find_absolute_paths(text)
        if abs_hits:
            errors.append(f"{doc.filename} 包含禁止的本机绝对路径: {abs_hits}")
        if doc.write_rule == "generated_readonly":
            ok, reason = verify_generated_signature(text)
            if not ok:
                errors.append(f"{doc.filename} 只读校验失败: {reason}")

    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def install_pre_commit_hook(ledger: ResearchLedger) -> Path:
    """Install a lightweight pre-commit hook calling `lab hook-pre-commit`."""
    hooks_dir = ledger.root / ".git" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    hook_path = hooks_dir / "pre-commit"
    script = (
        "#!/usr/bin/env sh\n"
        "# research-ledger early guardrail pre-commit hook\n"
        "# Note: hard enforcement boundary is protected remote main branch CI (`lab merge-check`).\n"
        "python -m research_ledger.cli hook-pre-commit\n"
    )
    try:
        with hook_path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(script)
    except FileExistsError:
        if hook_path.is_symlink() or not hook_path.is_file() or hook_path.read_bytes() not in (
            script.encode(), script.replace("\n", "\r\n").encode()
        ):
            raise
        return hook_path
    try:
        hook_path.chmod(hook_path.stat().st_mode | stat.S_IEXEC)
    except OSError:
        pass
    return hook_path
