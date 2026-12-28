"""Zero-GPU, zero-API-key end-to-end Research Ledger 0.8.0 walkthrough.

Demonstrates a complete synthetic strawberry leaf disease classification study
covering:
  1. Formal archive initialization & dataset/protocol/plan freezing
  2. Baseline run & targeted local reconciliation (`reconcile --readback`)
  3. Below-threshold ablation (`below_threshold_pending_review`)
  4. Technical failure preservation (`failed_tech` + `tech_failure`)
  5. Dataset-version drift detection (`drift_flags: dataset_ref_mismatch`)
  6. Cross-session handoff summary & comparability gate (`ranking_allowed=False`)
  7. Server-side anti-self-approval & drift-gate enforcement
  8. Matched recovery run + runtime consistency audit (`save_observation` / `lint_files`)
  9. Human adjudication (`citable` / `citable_restricted` / `unapproved`) & atomic formal export

NOTE: All datasets and model scores are synthetic instructional artifacts created
solely to reproduce Research Ledger workflows locally without GPUs or paid APIs.
For deterministic single-command reproduction, this script programmatically
simulates the `verifier` and `human_approver` roles; in real research, those
decisions must be performed independently by humans via `lab review --gui` or
`lab review`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_SRC = HERE.parent.parent / "src"
if REPO_SRC.is_dir() and str(REPO_SRC) not in sys.path:
    sys.path.insert(0, str(REPO_SRC))
if str(HERE / "experiments") not in sys.path:
    sys.path.insert(0, str(HERE / "experiments"))

from evaluate_classifier import evaluate_model  # noqa: E402
from research_ledger.errors import PermissionDeniedError, PrerequisiteError  # noqa: E402
from research_ledger.exporter import export_review_pack  # noqa: E402
from research_ledger.project import (  # noqa: E402
    init_project,
    reconcile_workspace,
    sync_append_only_projections,
)
from research_ledger.render import render_all_readonly_views  # noqa: E402
from research_ledger.review import (  # noqa: E402
    build_experiments_view,
    build_timeline_replay_view,
)
from research_ledger.runtime_audit import lint_files, save_observation  # noqa: E402


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mark_batch_verified(ledger: Any, batch_id: str) -> dict[str, Any]:
    """Record independent artifact verification after readback integrity checks."""
    state = ledger.fetch_all_state()
    row = next(b for b in state["batches"] if b["batch_id"] == batch_id)
    summary = json.loads(row["summary_json"]) if isinstance(row.get("summary_json"), str) else dict(row.get("summary") or {})
    return ledger.record_batch(
        batch_id=batch_id,
        plan_id=row["plan_id"],
        execution_status=row["execution_status"],
        verification_status="verified",
        config_version=row["config_version"],
        dataset_ref=row.get("dataset_ref"),
        protocol_ref=row.get("protocol_ref"),
        manifest_sha256=row["manifest_sha256"],
        summary=summary,
        actor="verifier",
    )


def run_walkthrough(*, out_dir: Path, lang: str = "zh") -> dict[str, Any]:
    is_zh = lang == "zh"
    archive_dir = out_dir / ("研究审阅包" if is_zh else "research-archive")
    export_dir = out_dir / ("正式审阅包导出" if is_zh else "exported-review-pack")
    data_v1 = HERE / "sample_data" / "strawberry_v1_holdout.csv"
    data_v2 = HERE / "sample_data" / "strawberry_v2_cleaned.csv"

    # ------------------------------------------------------------------
    # Stage 1: Initialize archive & freeze formal baseline dataset/plan
    # ------------------------------------------------------------------
    ledger = init_project(
        archive_dir,
        project_name=(
            "草莓叶片病害识别研究（合成教学基准）"
            if is_zh
            else "Strawberry Leaf Disease Classification (Synthetic Walkthrough)"
        ),
        objective_summary=(
            "在冻结的合成草莓叶片测试集 strawberry-v1（N=80，含 16 个低对比度模糊样本）上，"
            "评估加权病斑特征分类器相对欧氏质心基线的宏平均 F1 提升。"
            if is_zh
            else "Evaluate whether a blur-robust weighted diagnostic classifier improves macro-F1 "
            "over an unweighted Euclidean centroid baseline on the frozen synthetic holdout split "
            "strawberry-v1 (N=80, including 16 blurry field samples)."
        ),
        plan_summary=(
            "阶段 1 冻结 strawberry-v1 与 proto-cls-v1 -> 阶段 2 运行基线与消融 -> "
            "阶段 3 排查故障与数据漂移并补跑匹配对照 -> 阶段 4 人工裁决与正式导出"
            if is_zh
            else "Stage 1 freeze strawberry-v1 & proto-cls-v1 -> Stage 2 run baseline & ablation -> "
            "Stage 3 handle failure/drift & run matched comparison -> Stage 4 adjudicate & export"
        ),
        profile_name="academic-research",
        authority_mode="git_main_authority",
        lang=lang,
    )
    meta = ledger.get_meta_snapshot()
    project_uuid = meta["project_uuid"]

    # Freeze dataset & protocol via gated proposal + human approval
    freeze_ds = ledger.submit_gated_change(
        topic_key="freeze-strawberry-v1",
        event_type="activate_dataset_or_protocol",
        title="冻结 strawberry-v1 测试集与 proto-cls-v1 评测协议" if is_zh else "Freeze strawberry-v1 dataset and proto-cls-v1 protocol",
        grant_scope="strawberry-v1",
        payload={"dataset_ref": "strawberry-v1", "protocol_ref": "proto-cls-v1"},
        actor="agent",
    )
    ledger.approve_proposal(
        proposal_id=freeze_ds["proposal_id"],
        expected_content_sha256=freeze_ds["content_sha256"],
        approver_id="pi-reviewer",
        role="human_approver",
        verification_source="local_cli",
    )

    # Draft and freeze formal experiment plan with pre-registered macro_f1 >= 0.85 threshold
    plan_notes = (
        "正式对照方案（合成教学数据）：统一在 strawberry-v1 (N=80) 上以 macro_f1 作为主指标，"
        "预登记复盘门槛为 macro_f1 >= 0.85。"
        if is_zh
        else "Formal comparison plan (synthetic benchmark): evaluate on strawberry-v1 (N=80) "
        "using macro_f1 as primary metric with pre-registered review threshold macro_f1 >= 0.85."
    )
    ledger.upsert_draft_plan(
        plan_id="plan-leaf-cls-v1",
        title="草莓叶片病害分类正式对照方案" if is_zh else "Formal Strawberry Leaf Classification Comparison",
        dataset_ref="strawberry-v1",
        protocol_ref="proto-cls-v1",
        thresholds={"macro_f1": {"min": 0.85}},
        is_exploratory=False,
        notes=plan_notes,
        actor="agent",
    )
    freeze_plan = ledger.submit_gated_change(
        topic_key="freeze-plan-leaf-cls-v1",
        event_type="approve_experiment_plan",
        title="定稿冻结 plan-leaf-cls-v1" if is_zh else "Freeze formal plan plan-leaf-cls-v1",
        grant_scope="plan-leaf-cls-v1",
        payload={
            "plan_id": "plan-leaf-cls-v1",
            "title": "草莓叶片病害分类正式对照方案" if is_zh else "Formal Strawberry Leaf Classification Comparison",
            "version": 1,
            "is_exploratory": False,
            "dataset_ref": "strawberry-v1",
            "protocol_ref": "proto-cls-v1",
            "thresholds": {"macro_f1": {"min": 0.85}},
            "notes": plan_notes,
        },
        actor="agent",
    )
    ledger.approve_proposal(
        proposal_id=freeze_plan["proposal_id"],
        expected_content_sha256=freeze_plan["content_sha256"],
        approver_id="pi-reviewer",
        role="human_approver",
        verification_source="local_cli",
    )

    # ------------------------------------------------------------------
    # Stage 2: Baseline run (centroid on strawberry-v1) + targeted readback
    # ------------------------------------------------------------------
    b1_id = "batch-baseline-centroid"
    b1_dir = archive_dir / "evidence" / "runs" / b1_id
    b1_metrics = evaluate_model(dataset_path=data_v1, model_name="centroid", out_dir=b1_dir)
    _write_json(
        b1_dir / "run_manifest.json",
        {
            "batch_id": b1_id,
            "plan_id": "plan-leaf-cls-v1",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "centroid-v1",
            "dataset_ref": "strawberry-v1",
            "protocol_ref": "proto-cls-v1",
            "summary": {
                "run_name": "Euclidean centroid baseline on strawberry-v1",
                "parameters": {"model": "centroid", "distance": "l2_unweighted"},
                "results": {
                    "accuracy": b1_metrics["accuracy"],
                    "macro_f1": b1_metrics["macro_f1"],
                    "blurry_subset_accuracy": b1_metrics["blurry_subset_accuracy"],
                },
                "timeline_group": {
                    "task_title": "基线与方法对照" if is_zh else "Baseline and method comparison",
                    "group_title": "v1 冻结基线" if is_zh else "v1 frozen baseline",
                },
            },
            "artifacts": [
                {"path": "metrics.json", "evidence_id": "baseline-centroid-metrics", "visibility": "public"},
                {"path": "confusion_matrix.csv", "evidence_id": "baseline-centroid-cm", "visibility": "public"},
            ],
        },
    )
    b1_rb = reconcile_workspace(ledger, readback=[b1_id], capture_env=False)
    c1 = ledger.record_claim(
        pool_id="strawberry-v1",
        comparison_id="centroid-baseline",
        metric_name="macro_f1",
        evidence_version="ev://baseline-centroid-metrics",
        batch_id=b1_id,
        value_text=(
            f"{b1_metrics['macro_f1']:.4f} (acc={b1_metrics['accuracy']:.4f}, "
            f"blurry={b1_metrics['blurry_subset_accuracy']:.4f}, N=80)"
        ),
        numeric_value=b1_metrics["macro_f1"],
        verify_evidence_exists=True,
    )

    # ------------------------------------------------------------------
    # Stage 3: Below-threshold ablation (triggers neutral threshold notice)
    # ------------------------------------------------------------------
    b2_id = "batch-ablation-l1"
    b2_dir = archive_dir / "evidence" / "runs" / b2_id
    b2_metrics = evaluate_model(dataset_path=data_v1, model_name="l1_unweighted", out_dir=b2_dir)
    _write_json(
        b2_dir / "run_manifest.json",
        {
            "batch_id": b2_id,
            "plan_id": "plan-leaf-cls-v1",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "l1-ablation-v1",
            "dataset_ref": "strawberry-v1",
            "protocol_ref": "proto-cls-v1",
            "summary": {
                "run_name": "Ablation omitting white_patch_index and edge_necrosis (4-feature unweighted L1)",
                "parameters": {
                    "model": "l1_unweighted",
                    "features": ["green_ratio", "lesion_area_pct", "brown_spot_index", "blur_score"],
                },
                "results": {
                    "accuracy": b2_metrics["accuracy"],
                    "macro_f1": b2_metrics["macro_f1"],
                },
                "timeline_group": {
                    "task_title": "基线与方法对照" if is_zh else "Baseline and method comparison",
                    "group_title": "特征消融" if is_zh else "Feature ablation",
                },
            },
            "artifacts": [
                {"path": "metrics.json", "evidence_id": "ablation-l1-metrics", "visibility": "public"},
            ],
        },
    )
    b2_rb = reconcile_workspace(ledger, readback=[b2_id], capture_env=False)
    c2 = ledger.record_claim(
        pool_id="strawberry-v1",
        comparison_id="l1-ablation",
        metric_name="macro_f1",
        evidence_version="ev://ablation-l1-metrics",
        batch_id=b2_id,
        value_text=f"{b2_metrics['macro_f1']:.4f} (acc={b2_metrics['accuracy']:.4f}, N=80)",
        numeric_value=b2_metrics["macro_f1"],
        verify_evidence_exists=True,
    )

    # ------------------------------------------------------------------
    # Stage 4: Technical failure preserved (simulated OOM)
    # ------------------------------------------------------------------
    b3_id = "batch-weighted-oom"
    b3_dir = archive_dir / "evidence" / "runs" / b3_id
    b3_err = evaluate_model(
        dataset_path=data_v1,
        model_name="weighted_diagnostic",
        out_dir=b3_dir,
        simulate_oom=True,
    )
    _write_json(
        b3_dir / "run_manifest.json",
        {
            "batch_id": b3_id,
            "plan_id": "plan-leaf-cls-v1",
            "execution_status": "failed_tech",
            "verification_status": "pending_verify",
            "config_version": "weighted-bs256-oom",
            "dataset_ref": "strawberry-v1",
            "protocol_ref": "proto-cls-v1",
            "summary": {
                "run_name": "Weighted diagnostic classifier (batch_size=256 OOM)",
                "parameters": {"model": "weighted_diagnostic", "batch_size": 256},
                "timeline_group": {
                    "task_title": "基线与方法对照" if is_zh else "Baseline and method comparison",
                    "group_title": "加权病斑分类器" if is_zh else "Weighted diagnostic classifier",
                },
            },
            "artifacts": [
                {"path": "failure.log", "evidence_id": "weighted-oom-log", "visibility": "public"},
            ],
        },
    )
    b3_rb = reconcile_workspace(ledger, readback=[b3_id], capture_env=False)
    ledger.commit_event(
        event_type="failure_recorded",
        actor="agent",
        payload={
            "failure_id": f"fail-tech-{b3_id}",
            "batch_id": b3_id,
            "failure_kind": "tech_failure",
            "summary": (
                "加权分类器在 batch_size=256 下触发模拟显存不足（8 GiB 上限），已留存失败日志。"
                if is_zh
                else "Weighted diagnostic run failed with simulated OOM at batch_size=256 (8 GiB cap); failure log preserved."
            ),
            "attribution_status": "root_caused",
            "root_cause": b3_err["root_cause"],
        },
        idempotency_key=f"fail-tech-{b3_id}:root-caused",
    )

    # ------------------------------------------------------------------
    # Stage 5: Dataset drift run (cleaned strawberry-v2, N=64 -> triggers drift_flags)
    # ------------------------------------------------------------------
    b4_id = "batch-weighted-v2-drift"
    b4_dir = archive_dir / "evidence" / "runs" / b4_id
    b4_metrics = evaluate_model(dataset_path=data_v2, model_name="weighted_diagnostic", out_dir=b4_dir)
    _write_json(
        b4_dir / "run_manifest.json",
        {
            "batch_id": b4_id,
            "plan_id": "plan-leaf-cls-v1",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "weighted-v2-cleaned",
            "dataset_ref": "strawberry-v2",
            "protocol_ref": "proto-cls-v1",
            "summary": {
                "run_name": "Weighted diagnostic on cleaned strawberry-v2 (16 blurry samples removed)",
                "parameters": {"model": "weighted_diagnostic", "batch_size": 64, "drop_blurry": True},
                "results": {
                    "accuracy": b4_metrics["accuracy"],
                    "macro_f1": b4_metrics["macro_f1"],
                },
                "timeline_group": {
                    "task_title": "基线与方法对照" if is_zh else "Baseline and method comparison",
                    "group_title": "数据清洗偏离运行" if is_zh else "Cleaned-split drifted run",
                },
            },
            "artifacts": [
                {"path": "metrics.json", "evidence_id": "weighted-v2-metrics", "visibility": "public"},
                {"path": "confusion_matrix.csv", "evidence_id": "weighted-v2-cm", "visibility": "public"},
            ],
        },
    )
    b4_rb = reconcile_workspace(ledger, readback=[b4_id], capture_env=False)
    c4 = ledger.record_claim(
        pool_id="strawberry-v2",
        comparison_id="weighted-diagnostic-cleaned",
        metric_name="macro_f1",
        evidence_version="ev://weighted-v2-metrics",
        batch_id=b4_id,
        value_text=f"{b4_metrics['macro_f1']:.4f} (acc={b4_metrics['accuracy']:.4f}, N=64 cleaned)",
        numeric_value=b4_metrics["macro_f1"],
        verify_evidence_exists=True,
    )

    # Save handoff discussion prior to closing Session 1
    ledger.save_discussion(
        topic_key="handoff-after-v2-drift",
        title="会话 1 交接：v2 清洗集高分存在数据偏离，需在冻结集 v1 上补跑匹配对照"
        if is_zh
        else "Session 1 handoff: high v2 score has dataset drift; matched v1 run required",
        summary=(
            f"batch-weighted-v2-drift 在清洗集 strawberry-v2 (N=64) 上得到 macro_f1={b4_metrics['macro_f1']:.4f}，"
            f"但触发了 dataset_ref_mismatch 偏离标记，不可与 strawberry-v1 基线 ({b1_metrics['macro_f1']:.4f}) 直接做差。"
            "下一会话应改用 batch_size=64 在冻结集 strawberry-v1 (N=80) 上补跑 weighted_diagnostic。"
            if is_zh
            else f"batch-weighted-v2-drift reached macro_f1={b4_metrics['macro_f1']:.4f} on cleaned strawberry-v2 (N=64), "
            f"triggering dataset_ref_mismatch. It cannot be directly compared against the strawberry-v1 baseline ({b1_metrics['macro_f1']:.4f}). "
            "Next session should run weighted_diagnostic at batch_size=64 on frozen strawberry-v1 (N=80)."
        ),
        actor="agent",
        source="agent_proposal",
        confirmation="pending",
    )

    # ------------------------------------------------------------------
    # Stage 6: Cross-session handoff inspection & guardrail verification
    # ------------------------------------------------------------------
    handoff_before_recovery = build_timeline_replay_view(ledger, role="agent", lang=lang, handoff=True)

    # Guardrail test 0: Unverified (`pending_verify`) batch claim cannot be proposed as citable
    pending_verify_guardrail: dict[str, Any] = {"blocked": False}
    try:
        ledger.submit_gated_change(
            topic_key="premature-baseline-citable",
            event_type="adjudicate_claim_status",
            title="尝试在工件未校验前晋升结论" if is_zh else "Attempt citation promotion before artifact verification",
            grant_scope="strawberry-v1",
            payload={"claim_id": c1["claim_id"], "new_status": "citable"},
            actor="agent",
        )
    except PrerequisiteError as exc:
        if "batch_verified" not in exc.missing:
            raise AssertionError(f"Unexpected PrerequisiteError missing fields: {exc.missing}") from exc
        pending_verify_guardrail = {
            "blocked": True,
            "error_type": type(exc).__name__,
            "missing": list(exc.missing),
        }
    if not pending_verify_guardrail["blocked"]:
        raise AssertionError("Expected PrerequisiteError(missing=['batch_verified']) was not raised")

    # Programmatically simulate independent artifact verification for b1 and b4 (preserving drift flags on b4)
    _mark_batch_verified(ledger, b1_id)
    _mark_batch_verified(ledger, b4_id)

    # Even after artifact integrity passes, comparing strawberry-v1 vs strawberry-v2 is non-comparable
    incomparable_view = build_experiments_view(
        ledger,
        role="agent",
        lang=lang,
        compare_batch_ids=[b1_id, b4_id],
        baseline_batch_id=b1_id,
    )
    v1_vs_v2_ranking_allowed = incomparable_view["comparison"]["ranking_allowed"]
    v1_vs_v2_scope_comparable = incomparable_view["comparison"]["column_comparability"][b4_id][
        "comparable_to_baseline"
    ]
    v1_vs_v2_scope_reasons = incomparable_view["comparison"]["column_comparability"][b4_id][
        "scope_reasons"
    ]

    # Guardrail test 1: Agent cannot self-approve a claim
    c1_proposal = ledger.submit_gated_change(
        topic_key="adjudicate-baseline-centroid",
        event_type="adjudicate_claim_status",
        title="核准基线 macro_f1 为正式可引用" if is_zh else "Approve baseline macro_f1 as citable",
        grant_scope="strawberry-v1",
        payload={"claim_id": c1["claim_id"], "new_status": "citable"},
        actor="agent",
    )
    agent_self_approval_guardrail: dict[str, Any] = {"blocked": False}
    try:
        ledger.approve_proposal(
            proposal_id=c1_proposal["proposal_id"],
            expected_content_sha256=c1_proposal["content_sha256"],
            approver_id="agent-self",
            role="agent",
            verification_source="mcp",
        )
    except PermissionDeniedError as exc:
        if exc.status_code != 403:
            raise AssertionError(f"Expected HTTP 403 PermissionDeniedError, got {exc.status_code}") from exc
        agent_self_approval_guardrail = {
            "blocked": True,
            "error_type": type(exc).__name__,
            "status_code": exc.status_code,
        }
    if not agent_self_approval_guardrail["blocked"]:
        raise AssertionError("Expected PermissionDeniedError(403) was not raised for agent self-approval")

    # Guardrail test 2: Drifted v2 claim cannot be promoted to unrestricted `citable`
    drift_citable_guardrail: dict[str, Any] = {"blocked": False}
    try:
        drift_bad_prop = ledger.submit_gated_change(
            topic_key="bad-promote-v2-citable",
            event_type="adjudicate_claim_status",
            title="尝试将偏离数据集结论直接升为无限制可引用" if is_zh else "Attempt unrestricted citable promotion for drifted v2 claim",
            grant_scope="strawberry-v2",
            payload={"claim_id": c4["claim_id"], "new_status": "citable"},
            actor="agent",
        )
        ledger.approve_proposal(
            proposal_id=drift_bad_prop["proposal_id"],
            expected_content_sha256=drift_bad_prop["content_sha256"],
            approver_id="pi-reviewer",
            role="human_approver",
            verification_source="local_cli",
        )
    except PrerequisiteError as exc:
        if "drift_resolved_or_restricted" not in exc.missing:
            raise AssertionError(f"Unexpected PrerequisiteError missing fields: {exc.missing}") from exc
        drift_citable_guardrail = {
            "blocked": True,
            "error_type": type(exc).__name__,
            "missing": list(exc.missing),
        }
    if not drift_citable_guardrail["blocked"]:
        raise AssertionError("Expected PrerequisiteError(missing=['drift_resolved_or_restricted']) was not raised")

    # ------------------------------------------------------------------
    # Stage 7: Session 2 matched recovery run + point-of-use runtime audit
    # ------------------------------------------------------------------
    b5_id = "batch-weighted-v1-matched"
    b5_dir = archive_dir / "evidence" / "runs" / b5_id
    b5_params = {
        "model": "weighted_diagnostic",
        "drop_blurry": False,
        "blur_threshold": 0.65,
        "contrast_boost": 1.18,
    }
    # Write run_manifest.json first so point-of-use save_observation binds to the
    # declared parameters right before inference executes inside evaluate_model.
    _write_json(
        b5_dir / "run_manifest.json",
        {
            "batch_id": b5_id,
            "plan_id": "plan-leaf-cls-v1",
            "execution_status": "finished",
            "verification_status": "pending_verify",
            "config_version": "weighted-v1-matched",
            "dataset_ref": "strawberry-v1",
            "protocol_ref": "proto-cls-v1",
            "summary": {
                "run_name": "Matched weighted diagnostic on frozen strawberry-v1 (N=80)",
                "parameters": b5_params,
                "timeline_group": {
                    "task_title": "基线与方法对照" if is_zh else "Baseline and method comparison",
                    "group_title": "加权病斑分类器" if is_zh else "Weighted diagnostic classifier",
                },
            },
            "artifacts": [
                {"path": "metrics.json", "evidence_id": "weighted-v1-metrics", "visibility": "public"},
                {"path": "confusion_matrix.csv", "evidence_id": "weighted-v1-cm", "visibility": "public"},
                {"path": "observation.json", "evidence_id": "weighted-v1-observation", "visibility": "public"},
            ],
        },
    )
    obs_paths: list[Path] = []
    b5_metrics = evaluate_model(
        dataset_path=data_v1,
        model_name=b5_params["model"],
        out_dir=b5_dir,
        drop_blurry=b5_params["drop_blurry"],
        blur_threshold=b5_params["blur_threshold"],
        contrast_boost=b5_params["contrast_boost"],
        observe_fn=lambda resolved: obs_paths.append(
            save_observation(
                b5_dir,
                resolved,
                dataset_ref="strawberry-v1",
                protocol_ref="proto-cls-v1",
                stages=[("resolved_runtime", resolved)],
            )
        ),
    )
    obs_path = obs_paths[0]
    b5_rb = reconcile_workspace(ledger, readback=[b5_id], capture_env=False)
    lint_report = lint_files(ledger, b5_dir / "run_manifest.json", obs_path, "macro_f1")

    c5 = ledger.record_claim(
        pool_id="strawberry-v1",
        comparison_id="weighted-diagnostic-matched",
        metric_name="macro_f1",
        evidence_version="ev://weighted-v1-metrics",
        batch_id=b5_id,
        value_text=(
            f"{b5_metrics['macro_f1']:.4f} (acc={b5_metrics['accuracy']:.4f}, "
            f"blurry={b5_metrics['blurry_subset_accuracy']:.4f}, N=80)"
        ),
        numeric_value=b5_metrics["macro_f1"],
        verify_evidence_exists=True,
    )

    # Verify artifacts for matched v1 run before comparing scope & adjudicating
    _mark_batch_verified(ledger, b5_id)
    matched_view = build_experiments_view(
        ledger,
        role="agent",
        lang=lang,
        compare_batch_ids=[b1_id, b5_id],
        baseline_batch_id=b1_id,
    )
    v1_vs_v1_scope_comparable = matched_view["comparison"]["column_comparability"][b5_id][
        "comparable_to_baseline"
    ]

    # ------------------------------------------------------------------
    # Stage 8: Human adjudication (citable / citable_restricted / unapproved)
    # ------------------------------------------------------------------
    # Approve baseline (v1) -> citable
    ledger.approve_proposal(
        proposal_id=c1_proposal["proposal_id"],
        expected_content_sha256=c1_proposal["content_sha256"],
        approver_id="pi-reviewer",
        role="human_approver",
        verification_source="local_cli",
    )

    # Approve matched weighted diagnostic (v1) -> citable
    c5_prop = ledger.submit_gated_change(
        topic_key="adjudicate-weighted-v1-matched",
        event_type="adjudicate_claim_status",
        title="核准匹配对照加权分类器 macro_f1 为正式可引用"
        if is_zh
        else "Approve matched weighted diagnostic macro_f1 as citable",
        grant_scope="strawberry-v1",
        payload={"claim_id": c5["claim_id"], "new_status": "citable"},
        actor="agent",
    )
    ledger.approve_proposal(
        proposal_id=c5_prop["proposal_id"],
        expected_content_sha256=c5_prop["content_sha256"],
        approver_id="pi-reviewer",
        role="human_approver",
        verification_source="local_cli",
    )

    # Approve drifted v2 run -> citable_restricted with mandatory boundary_note
    c4_prop = ledger.submit_gated_change(
        topic_key="adjudicate-weighted-v2-restricted",
        event_type="adjudicate_claim_status",
        title="将清洗集 v2 结果核准为受限可引用（仅限无模糊子集说明）"
        if is_zh
        else "Approve cleaned v2 result as citable_restricted (non-blurry subset only)",
        grant_scope="strawberry-v2",
        payload={
            "claim_id": c4["claim_id"],
            "new_status": "citable_restricted",
            "boundary_note": (
                "仅适用于去除 16 个模糊样本后的清洗子集 strawberry-v2 (N=64)；"
                "不可与冻结全集 strawberry-v1 (N=80) 基线直接做差宣称增益。"
                if is_zh
                else "Valid only on cleaned subset strawberry-v2 (N=64, 16 blurry samples excluded); "
                "must not be compared against strawberry-v1 (N=80) baselines to claim improvement."
            ),
        },
        actor="agent",
    )
    ledger.approve_proposal(
        proposal_id=c4_prop["proposal_id"],
        expected_content_sha256=c4_prop["content_sha256"],
        approver_id="pi-reviewer",
        role="human_approver",
        verification_source="local_cli",
    )
    # Note: c2 (l1_unweighted ablation, macro_f1=0.7869 < 0.85) intentionally remains `unapproved`.

    # Render projections & export formal public review pack
    sync_append_only_projections(ledger)
    render_all_readonly_views(ledger)
    export_res = export_review_pack(ledger, export_dir, mode="formal", allowed_visibilities=("public",))

    # Read back final claim statuses directly from SQLite state (never hardcode in summary)
    final_state = ledger.fetch_all_state()
    claims_by_id = {row["claim_id"]: row for row in final_state["claims"]}
    c1_stored = claims_by_id[c1["claim_id"]]
    c2_stored = claims_by_id[c2["claim_id"]]
    c4_stored = claims_by_id[c4["claim_id"]]
    c5_stored = claims_by_id[c5["claim_id"]]
    assert c1_stored["status"] == "citable", f"Expected c1 citable, got {c1_stored['status']}"
    assert c2_stored["status"] == "unapproved", f"Expected c2 unapproved, got {c2_stored['status']}"
    assert c4_stored["status"] == "citable_restricted", f"Expected c4 citable_restricted, got {c4_stored['status']}"
    assert bool(c4_stored.get("boundary_note")), "Expected non-empty boundary_note on c4"
    assert c5_stored["status"] == "citable", f"Expected c5 citable, got {c5_stored['status']}"

    # Standalone instructional 2x2 diagnostic check (not recorded in ledger; preserves seq=31)
    with tempfile.TemporaryDirectory(prefix="rl-v2-diag-") as diag_td:
        v2_baseline_diag = evaluate_model(
            dataset_path=data_v2,
            model_name="centroid",
            out_dir=Path(diag_td),
        )

    summary = {
        "synthetic_disclaimer": "Synthetic instructional walkthrough; not empirical agronomic research.",
        "role_simulation_note": (
            "For deterministic local demonstration, this script programmatically simulates the "
            "`verifier` and `human_approver` roles; in real studies, human adjudication must occur "
            "independently via `lab review --gui` or `lab review`."
        ),
        "lang": lang,
        "archive_dir": str(archive_dir),
        "export_dir": str(export_dir),
        "project_uuid": project_uuid,
        "final_ledger_seq": ledger.get_ledger_seq(),
        "runs": {
            b1_id: {
                "dataset_ref": "strawberry-v1",
                "macro_f1": b1_metrics["macro_f1"],
                "accuracy": b1_metrics["accuracy"],
                "blurry_subset_accuracy": b1_metrics["blurry_subset_accuracy"],
                "drift": b1_rb["readback"][0]["drift"],
                "claim_id": c1["claim_id"],
                "claim_status": c1_stored["status"],
            },
            b2_id: {
                "dataset_ref": "strawberry-v1",
                "macro_f1": b2_metrics["macro_f1"],
                "accuracy": b2_metrics["accuracy"],
                "threshold_notices": c2["threshold_notices"],
                "drift": b2_rb["readback"][0]["drift"],
                "claim_id": c2["claim_id"],
                "claim_status": c2_stored["status"],
            },
            b3_id: {
                "dataset_ref": "strawberry-v1",
                "execution_status": "failed_tech",
                "root_cause": b3_err["root_cause"],
                "drift": b3_rb["readback"][0]["drift"],
            },
            b4_id: {
                "dataset_ref": "strawberry-v2",
                "macro_f1": b4_metrics["macro_f1"],
                "accuracy": b4_metrics["accuracy"],
                "drift": b4_rb["readback"][0]["drift"],
                "claim_id": c4["claim_id"],
                "claim_status": c4_stored["status"],
                "boundary_note": c4_stored["boundary_note"],
            },
            b5_id: {
                "dataset_ref": "strawberry-v1",
                "macro_f1": b5_metrics["macro_f1"],
                "accuracy": b5_metrics["accuracy"],
                "blurry_subset_accuracy": b5_metrics["blurry_subset_accuracy"],
                "drift": b5_rb["readback"][0]["drift"],
                "claim_id": c5["claim_id"],
                "claim_status": c5_stored["status"],
                "lint_runtime_status": lint_report["checks"]["runtime"]["status"],
                "lint_dataset_status": lint_report["checks"]["runtime:dataset_ref"]["status"],
                "lint_parameters_status": {
                    k: v["status"]
                    for k, v in lint_report["checks"].items()
                    if k.startswith("param:")
                },
            },
        },
        "diagnostic_v2_baseline_check": {
            "logged_to_ledger": False,
            "dataset_file": data_v2.name,
            "model": "centroid",
            "sample_count": v2_baseline_diag["sample_count"],
            "correct_count": v2_baseline_diag["correct_count"],
            "accuracy": v2_baseline_diag["accuracy"],
            "macro_f1": v2_baseline_diag["macro_f1"],
        },
        "guardrails_verified": {
            "v1_vs_v2_scope_comparable": v1_vs_v2_scope_comparable,
            "v1_vs_v2_scope_reasons": v1_vs_v2_scope_reasons,
            "v1_vs_v2_ranking_allowed": v1_vs_v2_ranking_allowed,
            "v1_vs_v1_scope_comparable": v1_vs_v1_scope_comparable,
            "pending_verify_promotion_blocked": pending_verify_guardrail["blocked"],
            "pending_verify_guardrail": pending_verify_guardrail,
            "agent_self_approval_blocked": agent_self_approval_guardrail["blocked"],
            "agent_self_approval_guardrail": agent_self_approval_guardrail,
            "drifted_unrestricted_citable_blocked": drift_citable_guardrail["blocked"],
            "drifted_citable_guardrail": drift_citable_guardrail,
            "handoff_task_datasets": [t.get("dataset_ref") for t in handoff_before_recovery.get("tasks", [])],
            "handoff_exceptions_seen": sum(
                t.get("attention", {}).get("current_exceptions", {}).get("count", 0)
                for t in handoff_before_recovery.get("tasks", [])
            ),
            "handoff_open_failures_seen": sum(
                t.get("attention", {}).get("open_failures", {}).get("count", 0)
                for t in handoff_before_recovery.get("tasks", [])
            ),
        },
        "export": {
            "file_count": export_res["file_count"],
            "in_scope_conflicts": export_res["in_scope_conflicts"],
        },
    }
    _write_json(out_dir / "walkthrough_summary.json", summary)
    return summary


def main() -> int:
    _configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="Run the zero-GPU synthetic strawberry leaf Research Ledger walkthrough."
    )
    parser.add_argument("--lang", choices=("zh", "en"), default="zh", help="Archive language (zh or en).")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Target output directory (must be empty or non-existent unless --force is passed).",
    )
    parser.add_argument("--force", action="store_true", help="Remove existing --out directory before running.")
    args = parser.parse_args()

    if args.out is None:
        target = Path(tempfile.mkdtemp(prefix="rl-strawberry-walkthrough-"))
    else:
        target = args.out.resolve()
        if target.exists() and any(target.iterdir()):
            if not args.force:
                print(
                    f"Refusing to overwrite non-empty directory: {target} (pass --force to recreate).",
                    file=sys.stderr,
                )
                return 2
            shutil.rmtree(target)
        target.mkdir(parents=True, exist_ok=True)

    summary = run_walkthrough(out_dir=target, lang=args.lang)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
