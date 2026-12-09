"""Scoped, visibility-filtered, atomically published review package exporter with ev:// resolution."""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Iterable

from .db import ResearchLedger
from .errors import ConflictBlockedError, EvidenceSecurityError, LedgerError
from .hashing import ensure_within_root, file_sha256, find_absolute_paths
from .project import sync_append_only_projections
from .render import render_readme

_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
_EV_URI_RE = re.compile(r"ev://([A-Za-z0-9._@-]+(?::[0-9a-f]{8,64})?)")
_SAFE_DIR_RE = re.compile(r"[^A-Za-z0-9._@-]")


def _parse_ev_uri(uri_or_ref: str) -> tuple[str, str | None]:
    raw = uri_or_ref.strip()
    if raw.startswith("ev://"):
        raw = raw[len("ev://") :]
    if "@sha256:" in raw:
        ev_id, sha_prefix = raw.split("@sha256:", 1)
        return ev_id, sha_prefix
    return raw, None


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


def _claim_in_scope(
    claim: dict[str, Any],
    *,
    scope_pools: set[str] | None,
    scope_batches: set[str] | None,
) -> bool:
    if scope_pools is None and scope_batches is None:
        return True
    if scope_pools is not None and scope_batches is not None:
        return claim["pool_id"] in scope_pools and claim["batch_id"] in scope_batches
    if scope_pools is not None:
        return claim["pool_id"] in scope_pools
    return claim["batch_id"] in scope_batches  # type: ignore[operator]


def _extract_ev_refs_from_text(text: str) -> list[str]:
    return [f"ev://{m.group(1)}" for m in _EV_URI_RE.finditer(text)]


def _atomic_publish_dir(staging: Path, target: Path) -> None:
    """Atomically swap validated staging directory into target without losing previous target on failure."""
    backup: Path | None = None
    try:
        if target.exists():
            backup = target.parent / f".{target.name}.backup-{uuid.uuid4().hex[:8]}"
            target.rename(backup)
        staging.rename(target)
    except Exception:
        if backup is not None and backup.exists() and not target.exists():
            try:
                backup.rename(target)
            except OSError:
                pass
        raise
    else:
        if backup is not None and backup.exists():
            shutil.rmtree(backup, ignore_errors=True)


def export_review_pack(
    ledger: ResearchLedger,
    output_dir: Path,
    *,
    scope_pools: list[str] | None = None,
    scope_batches: list[str] | None = None,
    mode: str = "formal",
    allowed_visibilities: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Export a self-contained review package validated strictly against scope & visibility rules.

    - Unrelated out-of-scope open conflicts NEVER block exporting this package.
    - In-scope open conflicts block `mode='formal'` (raising ConflictBlockedError),
      while `mode='review_with_conflicts'` exports with explicit dispute banner.
    - Packages ONLY allowed-visibility, in-scope registered evidence from content-addressed storage
      (NEVER blindly copies `evidence/`, preventing holdout/blind leaks and missing hosted artifacts).
    - Resolves & validates every `ev://` link, verifies every packaged artifact SHA-256, and guarantees
      zero absolute paths and zero broken relative links.
    - Builds in an isolated staging directory and publishes atomically ONLY after all checks pass,
      preserving any pre-existing `output_dir` untouched if validation fails.
    """
    if mode not in ("formal", "review_with_conflicts"):
        raise LedgerError(f"不支持的导出模式：{mode}（仅支持 formal / review_with_conflicts）")

    vis_list = list(allowed_visibilities) if allowed_visibilities is not None else ["public"]
    if not vis_list:
        raise LedgerError("allowed_visibilities 不能为空")
    for v in vis_list:
        ledger.vocab.validate("evidence_visibility", v)
    allowed_vis_set = frozenset(vis_list)

    sync_append_only_projections(ledger)
    state = ledger.fetch_all_state()
    claims_by_id = {c["claim_id"]: c for c in state["claims"]}
    evidence_by_id = {e["evidence_id"]: e for e in state["evidence"]}
    pools_set = set(scope_pools) if scope_pools is not None else None
    batches_set = set(scope_batches) if scope_batches is not None else None
    is_scoped = pools_set is not None or batches_set is not None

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

    # Identify in-scope claims and batches
    in_scope_claims = [
        c for c in state["claims"] if _claim_in_scope(c, scope_pools=pools_set, scope_batches=batches_set)
    ]
    in_scope_batch_ids: set[str] = set(batches_set or set())
    in_scope_batch_ids.update(str(c["batch_id"]) for c in in_scope_claims)
    if not is_scoped:
        in_scope_batch_ids.update(str(b["batch_id"]) for b in state["batches"])
    in_scope_batches = [b for b in state["batches"] if b["batch_id"] in in_scope_batch_ids]

    out = Path(output_dir).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = out.parent / f".{out.name}.staging-{uuid.uuid4().hex[:8]}"
    staging.mkdir(parents=True, exist_ok=False)

    try:
        # 1. Copy core markdown docs (except README.md which is rendered with filtered evidence below) + AGENTS.md
        for doc in ledger.profile.documents:
            if doc.id == "README":
                continue
            src = ledger.root / doc.filename
            if src.exists():
                shutil.copy2(src, staging / doc.filename)

        agents_src = ledger.root / "AGENTS.md"
        if agents_src.exists():
            shutil.copy2(agents_src, staging / "AGENTS.md")

        # Copy appendices (excluding any file explicitly registered with disallowed visibility)
        disallowed_rel_paths = {
            e["rel_path"]
            for e in state["evidence"]
            if e.get("rel_path") and e["visibility"] not in allowed_vis_set
        }
        appendices_dir = ledger.root / "appendices"
        if appendices_dir.exists():
            for f in sorted(appendices_dir.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(ledger.root).as_posix()
                    if rel in disallowed_rel_paths:
                        continue
                    dst = staging / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)

        # 2. Collect all referenced ev:// URIs from in-scope claims, in-scope batches, and markdown links
        required_ev_refs: list[tuple[str, str]] = []  # (source_label, ev_uri)
        for clm in in_scope_claims:
            ev_ver = str(clm.get("evidence_version") or "")
            if ev_ver.startswith("ev://"):
                required_ev_refs.append((f"claim:{clm['claim_id']}", ev_ver))
        for b in in_scope_batches:
            for field in ("dataset_ref", "protocol_ref", "summary_json"):
                val = str(b.get(field) or "")
                for uri in _extract_ev_refs_from_text(val):
                    required_ev_refs.append((f"batch:{b['batch_id']}", uri))

        rel_md_links_to_evidence: set[str] = set()
        for md_file in sorted(staging.rglob("*.md")):
            rel_md = md_file.relative_to(staging).as_posix()
            text = md_file.read_text(encoding="utf-8")
            for m in _MD_LINK_RE.finditer(text):
                target = m.group(1).strip()
                if target.startswith("ev://"):
                    required_ev_refs.append((rel_md, target))
                elif not target.startswith(("http://", "https://", "mailto:", "#")):
                    target_clean = target.split("#", 1)[0]
                    if target_clean:
                        norm_rel = (Path(rel_md).parent / target_clean).as_posix().lstrip("./")
                        if norm_rel.startswith("evidence/"):
                            rel_md_links_to_evidence.add(norm_rel)

        # 3. Validate referenced ev:// URIs and build the allowed evidence manifest
        broken_links: list[dict[str, Any]] = []
        visibility_violations: list[dict[str, Any]] = []
        integrity_violations: list[dict[str, Any]] = []
        selected_ids: set[str] = set()

        for src_label, ev_uri in required_ev_refs:
            ev_id, sha_prefix = _parse_ev_uri(ev_uri)
            rec = evidence_by_id.get(ev_id)
            if rec is None:
                broken_links.append({"file": src_label, "link": ev_uri, "reason": "unregistered_evidence"})
                continue
            if sha_prefix and not str(rec["sha256"]).startswith(sha_prefix):
                integrity_violations.append(
                    {
                        "file": src_label,
                        "link": ev_uri,
                        "expected_sha_prefix": sha_prefix,
                        "actual_sha256": rec["sha256"],
                    }
                )
                continue
            if rec["visibility"] not in allowed_vis_set:
                visibility_violations.append(
                    {
                        "file": src_label,
                        "link": ev_uri,
                        "visibility": rec["visibility"],
                        "allowed_visibilities": sorted(allowed_vis_set),
                    }
                )
                continue
            selected_ids.add(ev_id)

        # Also include in-scope registered evidence matching allowed visibilities
        for rec in state["evidence"]:
            if rec["visibility"] not in allowed_vis_set:
                continue
            ev_id = rec["evidence_id"]
            if not is_scoped:
                selected_ids.add(ev_id)
                continue
            summary = json.loads(rec["summary_json"])
            rel_path = str(rec.get("rel_path") or "")
            if (
                (pools_set is not None and summary.get("pool_id") in pools_set)
                or (summary.get("batch_id") in in_scope_batch_ids)
                or any(rel_path.startswith(f"evidence/runs/{bid}/") for bid in in_scope_batch_ids)
                or (rel_path in rel_md_links_to_evidence)
            ):
                selected_ids.add(ev_id)

        # 4. Package selected allowed evidence from content-addressed store & verify SHA-256 item-by-item
        evidence_manifest: list[dict[str, Any]] = []
        packaged_ids: set[str] = set()
        for ev_id in sorted(selected_ids):
            rec = evidence_by_id[ev_id]
            summary = json.loads(rec["summary_json"])
            safe_id = _SAFE_DIR_RE.sub("_", ev_id)
            fname = Path(str(summary.get("filename") or f"{safe_id}.dat")).name

            if rec["availability"] == "hosted_available":
                store_rel = rec.get("store_rel_path")
                if not store_rel:
                    integrity_violations.append(
                        {"evidence_id": ev_id, "reason": "missing_store_rel_path"}
                    )
                    continue
                src_blob = ensure_within_root(ledger.store_dir, ledger.store_dir / store_rel)
                if not src_blob.exists():
                    integrity_violations.append(
                        {"evidence_id": ev_id, "sha256": rec["sha256"], "reason": "hosted_blob_missing"}
                    )
                    continue
                actual_sha = file_sha256(src_blob)
                if actual_sha != rec["sha256"]:
                    integrity_violations.append(
                        {
                            "evidence_id": ev_id,
                            "expected_sha256": rec["sha256"],
                            "actual_sha256": actual_sha,
                            "reason": "sha256_mismatch",
                        }
                    )
                    continue

                pack_rel = f"evidence/artifacts/{safe_id}/{fname}"
                dst_blob = ensure_within_root(staging, staging / pack_rel)
                dst_blob.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_blob, dst_blob)

                # If an exported doc links to this verified artifact via its workspace rel_path, place verified copy there too
                rel_path = rec.get("rel_path")
                if rel_path and rel_path in rel_md_links_to_evidence:
                    rel_dst = ensure_within_root(staging, staging / rel_path)
                    rel_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_blob, rel_dst)

                packaged_ids.add(ev_id)
                evidence_manifest.append(
                    {
                        "evidence_id": ev_id,
                        "uri": rec["uri"],
                        "logical_key": rec.get("logical_key") or ev_id,
                        "version": int(rec.get("version") or 1),
                        "sha256": rec["sha256"],
                        "size_bytes": int(rec["size_bytes"]),
                        "visibility": rec["visibility"],
                        "availability": "hosted_available",
                        "pack_path": pack_rel,
                        "summary_included": True,
                        "artifact_included": True,
                        "verified": True,
                        "verification_state": "artifact_sha256_verified",
                    }
                )
            else:
                # local_only (>20MB) artifact: export summary metadata stub ONLY; raw bytes NOT verified in pack
                stub_rel = f"evidence/summaries/{safe_id}.summary.json"
                stub_dst = ensure_within_root(staging, staging / stub_rel)
                stub_dst.parent.mkdir(parents=True, exist_ok=True)
                stub_payload = {
                    "evidence_id": ev_id,
                    "uri": rec["uri"],
                    "logical_key": rec.get("logical_key") or ev_id,
                    "version": int(rec.get("version") or 1),
                    "sha256": rec["sha256"],
                    "size_bytes": int(rec["size_bytes"]),
                    "visibility": rec["visibility"],
                    "availability": "local_only",
                    "source_host": rec["source_host"],
                    "summary": summary,
                    "verification_state": "summary_only_unverified",
                    "notice": "摘要已收录，原始件位于源主机且尚未在导出包内复核字节内容",
                }
                stub_dst.write_text(json.dumps(stub_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                packaged_ids.add(ev_id)
                evidence_manifest.append(
                    {
                        "evidence_id": ev_id,
                        "uri": rec["uri"],
                        "logical_key": rec.get("logical_key") or ev_id,
                        "version": int(rec.get("version") or 1),
                        "sha256": rec["sha256"],
                        "size_bytes": int(rec["size_bytes"]),
                        "visibility": rec["visibility"],
                        "availability": "local_only",
                        "source_host": rec["source_host"],
                        "pack_path": stub_rel,
                        "summary_included": True,
                        "artifact_included": False,
                        "verified": False,
                        "verification_state": "summary_only_unverified",
                    }
                )

        # 5. Render visibility- and scope-filtered README.md into staging
        readme_doc = ledger.profile.doc_by_id("README")
        readme_name = readme_doc.filename if readme_doc else "README.md"
        readme_path = staging / readme_name
        readme_text = render_readme(
            ledger,
            allowed_visibilities=allowed_vis_set,
            evidence_ids=packaged_ids,
        )
        if mode == "review_with_conflicts" and in_scope_conflicts:
            banner = (
                "> **[复核用审阅包 · 含待裁决争议]** 本导出包引用范围内包含 "
                f"{len(in_scope_conflicts)} 条未决冲突，仅用于外部评审与裁决，严禁直接作为论文定稿引用。\n\n"
            )
            readme_text = banner + readme_text
        readme_path.write_text(readme_text, encoding="utf-8")

        # 6. Validate zero absolute paths, zero broken relative links, and resolved ev:// links across staging
        abs_path_violations: list[dict[str, Any]] = []
        for md_file in sorted(staging.rglob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            rel_md = md_file.relative_to(staging).as_posix()
            abs_hits = find_absolute_paths(text)
            if abs_hits:
                abs_path_violations.append({"file": rel_md, "paths": abs_hits})
            for m in _MD_LINK_RE.finditer(text):
                target = m.group(1).strip()
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                if target.startswith("ev://"):
                    ev_id, _ = _parse_ev_uri(target)
                    if ev_id not in packaged_ids and not any(
                        b.get("file") == rel_md and b.get("link") == target for b in broken_links
                    ) and not any(
                        v.get("file") == rel_md and v.get("link") == target for v in visibility_violations
                    ):
                        broken_links.append({"file": rel_md, "link": target, "reason": "not_packaged"})
                    continue
                target_clean = target.split("#", 1)[0]
                if not target_clean:
                    continue
                try:
                    resolved = ensure_within_root(staging, md_file.parent / target_clean)
                except EvidenceSecurityError:
                    broken_links.append({"file": rel_md, "link": target, "reason": "escapes_pack_root"})
                    continue
                if not resolved.exists():
                    broken_links.append({"file": rel_md, "link": target})

        if visibility_violations:
            raise EvidenceSecurityError(f"导出校验失败：检测到超出允许可见性范围的隔离证据引用：{visibility_violations}")
        if integrity_violations:
            raise EvidenceSecurityError(f"导出校验失败：证据完整性校验未通过：{integrity_violations}")
        if abs_path_violations:
            raise LedgerError(f"导出校验失败：检测到禁止的本机绝对路径：{abs_path_violations}")
        if broken_links:
            raise LedgerError(f"导出校验失败：检测到断链或未登记 ev:// 引用：{broken_links}")

        unverified_local_only = [e["evidence_id"] for e in evidence_manifest if not e["verified"]]
        manifest = {
            "schema_version": "2.2.0",
            "project_name": state["meta"].get("project_name", ""),
            "profile_name": ledger.profile.profile_name,
            "ledger_seq": state["meta"]["ledger_seq"],
            "export_mode": mode,
            "scope_pools": scope_pools,
            "scope_batches": scope_batches,
            "allowed_visibilities": sorted(allowed_vis_set),
            "in_scope_conflicts": [c["conflict_id"] for c in in_scope_conflicts],
            "evidence_manifest": evidence_manifest,
            "unverified_local_only_evidence": unverified_local_only,
            "files": {
                f.relative_to(staging).as_posix(): file_sha256(f)
                for f in sorted(staging.rglob("*"))
                if f.is_file()
            },
        }
        manifest_path = staging / "REVIEW_PACK_MANIFEST.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # 7. Publish atomically ONLY after all validations succeed
        _atomic_publish_dir(staging, out)

        return {
            "output_dir": str(out),
            "mode": mode,
            "ledger_seq": state["meta"]["ledger_seq"],
            "file_count": len(manifest["files"]),
            "evidence_count": len(evidence_manifest),
            "allowed_visibilities": sorted(allowed_vis_set),
            "in_scope_conflicts": len(in_scope_conflicts),
            "manifest_path": str(out / "REVIEW_PACK_MANIFEST.json"),
        }
    except Exception:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        raise
