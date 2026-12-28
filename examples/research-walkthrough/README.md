# End-to-End Strawberry Leaf Disease Classification Walkthrough (Synthetic Benchmark)

> **Synthetic Data & Role-Simulation Disclosure**:
> 1. All feature tables in `sample_data/` and the deterministic evaluator in `experiments/evaluate_classifier.py` are **synthetic instructional artifacts** designed to reproduce Research Ledger `0.8.0` governance workflows locally without GPUs, deep-learning libraries, or paid LLM APIs. They do not represent empirical agronomic findings.
> 2. For deterministic single-command reproduction, `run_walkthrough.py` **programmatically simulates the `verifier` and `human_approver` roles** inside the script. In real studies, independent artifact verification and claim adjudication must be performed by human researchers through a dedicated human channel (`lab review --gui`, `lab review`, or Git PR).
> 3. **Known `0.8.0` localization note**: While `08-current-progress.md` and `walkthrough_summary.json` render in English under `--lang en`, some append-only projection entries in `05`, `06`, `07`, `TIMELINE.md`, and `missing-information.md` currently inherit Chinese boilerplate strings from the frozen `0.8.0` core package.
>
> [中文说明](README_ZH.md) · [Design Philosophy & Evolution](../../docs/DESIGN_PHILOSOPHY.md) · [Bilingual Glossary](../../docs/GLOSSARY.md)

---

## 1. Governance Workflows Reproduced

Running `run_walkthrough.py` generates a complete `academic-research` archive (`00–08` documents, `TIMELINE.md`, SQLite ledger, immutable `evidence/` artifacts, and an atomically verified formal review pack), exercising six recurring research scenarios:

1. **Archive initialization & baseline freezing**: Creates an `academic-research` archive and approves gated proposals freezing dataset `strawberry-v1` ($N=80$, including 16 blurry field samples), protocol `proto-cls-v1`, and formal plan `plan-leaf-cls-v1` (with pre-registered review threshold `macro_f1 >= 0.85`).
2. **Baseline run & targeted local readback**: Evaluates the unweighted Euclidean centroid baseline (`batch-baseline-centroid`), ingests artifacts via `reconcile --readback` to derive SHA-256 digests deterministically, and records an initial `unapproved` claim (`macro_f1 = 0.9004`).
3. **Below-threshold ablation (neutral recording)**: Runs `l1_unweighted`—an unweighted L1 ablation over 4 features (`green_ratio`, `lesion_area_pct`, `brown_spot_index`, `blur_score`) omitting `white_patch_index` and `edge_necrosis` (`batch-ablation-l1`, `macro_f1 = 0.7869 < 0.85`)—automatically recording a neutral `below_threshold_pending_review` entry in `06-failures-and-negative-findings.md` rather than auto-declaring the method invalid.
4. **Technical failure preservation**: Executes a simulated out-of-memory run (`batch-weighted-oom`, `execution_status = failed_tech`), retaining its failure log and root-cause record across `05` and `06`.
5. **Dataset drift detection & cross-session comparability gate**: Evaluates the weighted classifier on cleaned subset `strawberry-v2` ($N=64$, 16 blurry samples excluded; `batch-weighted-v2-drift`), where `macro_f1` appears to jump to `0.9688` (+6.84 percentage points over the `v1` baseline). The engine attaches `drift_flags` (`dataset_ref_mismatch`), sets `ranking_allowed = false` when comparing `v1` against `v2`, blocks agent self-approval, and blocks promoting the drifted claim to unrestricted `citable`.
6. **Matched recovery run, runtime consistency audit & tiered adjudication**: Runs the matched evaluation on frozen `strawberry-v1` (`batch-weighted-v1-matched`, true `macro_f1 = 0.9256`, blurry-subset accuracy rising from `0.6250` to `0.7500`), captures a runtime observation via `save_observation`, verifies plan vs. manifest vs. observation offline via `lint_files`, simulates human adjudication into `citable`, `citable_restricted` (with mandatory `boundary_note`), and `unapproved` (verified by reading back SQLite state), and exports a verified public formal review pack.

### Why Blocking Direct `v1` vs. `v2` Comparison Matters

Evaluating the unmodified Euclidean centroid baseline on the cleaned `strawberry-v2` subset ($N=64$) yields the following $2 \times 2$ comparison:

| Classifier | Frozen Full Split `strawberry-v1` ($N=80$) | Cleaned Subset `strawberry-v2` ($N=64$) |
| --- | ---: | ---: |
| Unweighted centroid baseline (`centroid`) | `0.9004` | **`0.9688`** |
| Blur-aware weighted prototype (`weighted_diagnostic`) | `0.9256` | **`0.9688`** |
| Matched within-split gain ($\Delta \text{macro-F1}$) | **`+2.52` pp** | **`0.00` pp** |

Removing the 16 blurry samples alone raises the baseline to the exact same `0.9688` score. Comparing `0.9688` (`v2`) directly against `0.9004` (`v1`) would misattribute dataset cleaning as a `+6.84`-point algorithmic gain; Research Ledger's `drift_flags`, comparability checks, and `citable_restricted` gate are designed specifically to intercept this error.

---

## 2. Directory Layout

```text
examples/research-walkthrough/
├── README.md                          # This guide
├── README_ZH.md                       # Chinese guide
├── sample_data/
│   ├── strawberry_v1_holdout.csv      # Frozen split strawberry-v1 (N=80, 16 blurry samples)
│   └── strawberry_v2_cleaned.csv      # Cleaned split strawberry-v2 (N=64, blurry samples removed)
├── experiments/
│   └── evaluate_classifier.py         # Zero-dependency deterministic classifier & metrics evaluator
└── run_walkthrough.py                 # Single-command reproducible walkthrough script
```

---

## 3. Quick Run (No GPU, No API Key Required)

From the repository root (Python 3.11+):

```bash
python examples/research-walkthrough/run_walkthrough.py --lang en --out ./tmp-strawberry-demo
```

For a Chinese archive:

```bash
python examples/research-walkthrough/run_walkthrough.py --lang zh --out ./tmp-strawberry-demo-zh
```

Inspect the generated outputs:
- `tmp-strawberry-demo/walkthrough_summary.json`: computed metrics, drift flags, guardrail assertions, and export summary;
- `tmp-strawberry-demo/research-archive/08-current-progress.md`: generated active status view separating `citable`, `citable_restricted`, and `unapproved` claims;
- `tmp-strawberry-demo/research-archive/06-failures-and-negative-findings.md`: preserved technical failure and neutral threshold notice;
- `tmp-strawberry-demo/exported-review-pack/`: atomically verified public review pack.

To explore the generated archive in the local read-only Research Review workbench:

```bash
lab --root ./tmp-strawberry-demo/research-archive review-ui --open
```
