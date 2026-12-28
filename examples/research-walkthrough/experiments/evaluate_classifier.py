"""Deterministic, zero-dependency synthetic strawberry leaf disease evaluator.

NOTE: This script and its paired CSV datasets are synthetic instructional data
created solely to demonstrate Research Ledger workflows without GPUs, deep
learning frameworks, or external API keys. They do not represent empirical
agronomic findings.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

FEATURES = (
    "green_ratio",
    "lesion_area_pct",
    "brown_spot_index",
    "white_patch_index",
    "edge_necrosis",
    "blur_score",
)

CLASSES = (
    "healthy",
    "leaf_scorch",
    "powdery_mildew",
    "angular_leaf_spot",
)

# Fixed reference prototypes derived from a separate synthetic training split.
PROTOTYPES: dict[str, dict[str, float]] = {
    "healthy": {
        "green_ratio": 0.84,
        "lesion_area_pct": 0.04,
        "brown_spot_index": 0.05,
        "white_patch_index": 0.04,
        "edge_necrosis": 0.05,
        "blur_score": 0.25,
    },
    "leaf_scorch": {
        "green_ratio": 0.56,
        "lesion_area_pct": 0.34,
        "brown_spot_index": 0.32,
        "white_patch_index": 0.08,
        "edge_necrosis": 0.78,
        "blur_score": 0.25,
    },
    "powdery_mildew": {
        "green_ratio": 0.62,
        "lesion_area_pct": 0.30,
        "brown_spot_index": 0.12,
        "white_patch_index": 0.76,
        "edge_necrosis": 0.18,
        "blur_score": 0.25,
    },
    "angular_leaf_spot": {
        "green_ratio": 0.54,
        "lesion_area_pct": 0.36,
        "brown_spot_index": 0.76,
        "white_patch_index": 0.10,
        "edge_necrosis": 0.34,
        "blur_score": 0.25,
    },
}

# Feature weights for the weighted diagnostic model (down-weights blur_score and
# emphasizes discriminative lesion/necrosis cues).
DIAGNOSTIC_WEIGHTS: dict[str, float] = {
    "green_ratio": 1.1,
    "lesion_area_pct": 1.4,
    "brown_spot_index": 2.6,
    "white_patch_index": 2.6,
    "edge_necrosis": 2.5,
    "blur_score": 0.15,
}


def load_dataset(csv_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            parsed: dict[str, Any] = {
                "sample_id": row["sample_id"],
                "label": row["label"],
                "is_blurry": row["is_blurry"].strip().lower() == "true",
            }
            for feat in FEATURES:
                parsed[feat] = float(row[feat])
            rows.append(parsed)
    return rows


def _predict_centroid(row: dict[str, Any]) -> str:
    """Standard Euclidean nearest-prototype baseline across all 6 features."""
    best_cls = CLASSES[0]
    best_dist = float("inf")
    for cls in CLASSES:
        proto = PROTOTYPES[cls]
        dist = math.sqrt(sum((row[f] - proto[f]) ** 2 for f in FEATURES))
        if dist < best_dist:
            best_dist = dist
            best_cls = cls
    return best_cls


def _predict_l1_unweighted(row: dict[str, Any]) -> str:
    """Ablation: unweighted L1 distance over 4 features (omitting white_patch_index and edge_necrosis)."""
    subset = ("green_ratio", "lesion_area_pct", "brown_spot_index", "blur_score")
    best_cls = CLASSES[0]
    best_dist = float("inf")
    for cls in CLASSES:
        proto = PROTOTYPES[cls]
        dist = sum(abs(row[f] - proto[f]) for f in subset)
        if dist < best_dist:
            best_dist = dist
            best_cls = cls
    return best_cls


def _predict_weighted_diagnostic(
    row: dict[str, Any],
    *,
    blur_threshold: float = 0.65,
    contrast_boost: float = 1.18,
) -> str:
    """Blur-aware weighted-L2 prototype classifier with contrast compensation for blur_score > blur_threshold."""
    blur = row["blur_score"]
    boost = contrast_boost if blur > blur_threshold else 1.0
    adjusted = {
        "green_ratio": row["green_ratio"],
        "lesion_area_pct": row["lesion_area_pct"],
        "brown_spot_index": min(1.0, row["brown_spot_index"] * boost),
        "white_patch_index": min(1.0, row["white_patch_index"] * boost),
        "edge_necrosis": min(1.0, row["edge_necrosis"] * boost),
        "blur_score": blur,
    }
    best_cls = CLASSES[0]
    best_dist = float("inf")
    for cls in CLASSES:
        proto = PROTOTYPES[cls]
        dist = math.sqrt(
            sum(DIAGNOSTIC_WEIGHTS[f] * ((adjusted[f] - proto[f]) ** 2) for f in FEATURES)
        )
        if dist < best_dist:
            best_dist = dist
            best_cls = cls
    return best_cls


MODELS = {
    "centroid": _predict_centroid,
    "l1_unweighted": _predict_l1_unweighted,
    "weighted_diagnostic": _predict_weighted_diagnostic,
}


def evaluate_model(
    *,
    dataset_path: Path,
    model_name: str,
    out_dir: Path,
    simulate_oom: bool = False,
    drop_blurry: bool = False,
    blur_threshold: float = 0.65,
    contrast_boost: float = 1.18,
    observe_fn: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    if model_name not in MODELS:
        raise ValueError(f"Unsupported model: {model_name}. Choose from {sorted(MODELS)}")

    if simulate_oom:
        log_path = out_dir / "failure.log"
        log_path.write_text(
            "ERROR: SimulatedOutOfMemoryError: requested batch_size=256 exceeded "
            "simulated 8 GiB memory budget during feature extraction on epoch 1.\n",
            encoding="utf-8",
        )
        return {
            "status": "failed_tech",
            "model": model_name,
            "dataset": dataset_path.name,
            "error_log": str(log_path),
            "root_cause": "Simulated OOM: batch_size=256 exceeded 8 GiB memory budget",
        }

    resolved_params: dict[str, Any] = {
        "model": model_name,
        "drop_blurry": bool(drop_blurry),
        "blur_threshold": float(blur_threshold),
        "contrast_boost": float(contrast_boost),
    }
    if observe_fn is not None:
        observe_fn(dict(resolved_params))

    rows = load_dataset(dataset_path)
    if drop_blurry:
        rows = [r for r in rows if not r["is_blurry"]]
    predictor = MODELS[model_name]

    matrix: dict[str, Counter[str]] = {c: Counter() for c in CLASSES}
    predictions: list[dict[str, Any]] = []
    correct = 0
    for row in rows:
        if model_name == "weighted_diagnostic":
            pred = _predict_weighted_diagnostic(
                row,
                blur_threshold=blur_threshold,
                contrast_boost=contrast_boost,
            )
        else:
            pred = predictor(row)
        true = row["label"]
        matrix[true][pred] += 1
        if pred == true:
            correct += 1
        predictions.append(
            {
                "sample_id": row["sample_id"],
                "true_label": true,
                "pred_label": pred,
                "is_blurry": row["is_blurry"],
                "correct": pred == true,
            }
        )

    n = len(rows)
    accuracy = round(correct / n, 4) if n else 0.0
    per_class: dict[str, dict[str, float]] = {}
    f1_scores: list[float] = []
    for cls in CLASSES:
        tp = matrix[cls][cls]
        fp = sum(matrix[other][cls] for other in CLASSES if other != cls)
        fn = sum(matrix[cls][other] for other in CLASSES if other != cls)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        per_class[cls] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": tp + fn,
        }
        f1_scores.append(f1)

    macro_f1 = round(sum(f1_scores) / len(CLASSES), 4)
    blurry_rows = [p for p in predictions if p["is_blurry"]]
    blurry_acc = (
        round(sum(1 for p in blurry_rows if p["correct"]) / len(blurry_rows), 4)
        if blurry_rows
        else None
    )

    metrics = {
        "synthetic_disclaimer": "Synthetic instructional benchmark; not empirical agronomic data.",
        "model": model_name,
        "dataset_file": dataset_path.name,
        "sample_count": n,
        "blurry_sample_count": len(blurry_rows),
        "correct_count": correct,
        "accuracy": accuracy,
        "macro_f1": macro_f1,
        "blurry_subset_accuracy": blurry_acc,
        "per_class": per_class,
    }

    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    cm_path = out_dir / "confusion_matrix.csv"
    with cm_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["true\\pred", *CLASSES])
        for true_cls in CLASSES:
            writer.writerow([true_cls, *[matrix[true_cls][pred_cls] for pred_cls in CLASSES]])

    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate synthetic strawberry leaf classifiers.")
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--model", required=True, choices=sorted(MODELS))
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--simulate-oom", action="store_true")
    args = parser.parse_args()

    result = evaluate_model(
        dataset_path=args.dataset,
        model_name=args.model,
        out_dir=args.out_dir,
        simulate_oom=args.simulate_oom,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("status") == "failed_tech" else 0


if __name__ == "__main__":
    sys.exit(main())
