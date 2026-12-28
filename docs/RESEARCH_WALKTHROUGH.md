# From Experimental Design to Manuscript Verification: End-to-End Research Walkthrough

> **A Complete Multi-Session Study on Synthetic Strawberry Leaf Disease Classification: Baseline Freezing, Failure Preservation, Drift Interception, Cross-Session Handoff, and Citation Traceability**
>
> [中文版](RESEARCH_WALKTHROUGH_ZH.md) · [5-Minute Tutorial](TUTORIAL.md) · [Design Philosophy & Evolution](DESIGN_PHILOSOPHY.md) · [Runnable Example Source](../examples/research-walkthrough/README.md)

---

> **Synthetic Data, Role-Simulation, and `0.8.0` Localization Disclosures**
>
> 1. Every metric, batch ID, evidence URI, and ledger excerpt in this walkthrough is deterministically computed by [examples/research-walkthrough/run_walkthrough.py](../examples/research-walkthrough/run_walkthrough.py) using standard-library Python—requiring **no GPU, no deep-learning framework, and no paid LLM API**.
> 2. The paired CSV files (`strawberry_v1_holdout.csv` and `strawberry_v2_cleaned.csv`) are **synthetic instructional datasets** built solely to demonstrate Research Ledger `0.8.0` governance workflows; they do not represent empirical agronomic findings.
> 3. For single-command local reproduction, `run_walkthrough.py` programmatically simulates the `verifier` and `human_approver` roles. In actual research, independent artifact verification and claim adjudication must be performed by human researchers via dedicated human channels (`lab review --gui`, `lab review`, or Git PR).
> 4. *Known `0.8.0` localization note*: Under `--lang en`, `08-current-progress.md` and `walkthrough_summary.json` render in English, while certain append-only projection entries in `05`, `06`, `07`, `TIMELINE.md`, and `missing-information.md` currently inherit Chinese boilerplate strings from the frozen `0.8.0` core package.

**Prerequisites**: If you have not yet installed Research Ledger or connected your AI client (Codex, Antigravity, etc.), see [Install & Diagnostics](INSTALL.md) or the [5-Minute Tutorial](TUTORIAL.md) first. This guide omits installation steps and focuses on *when* and *how* the ledger intervenes across a realistic multi-session study.

Run the following command from the repository root to reproduce every artifact discussed below locally:

```bash
python examples/research-walkthrough/run_walkthrough.py --lang en --out ./tmp-strawberry-demo
```

---

## 1. Without a Ledger: How Multi-Session AI Research Breaks Down by Chat #4

Consider a typical computer vision study: **evaluating whether a blur-aware weighted diagnostic prototype classifier (`weighted_diagnostic`) improves four-class strawberry leaf disease classification over an unweighted Euclidean centroid baseline (`centroid`).**

Without structured governance, four independent chat sessions commonly unfold as follows:

- **Session 1**: Freeze holdout split `strawberry-v1` ($N=80$, including 16 low-contrast blurry field samples), evaluate the centroid baseline (`macro_f1 = 0.9004`), and run a 4-feature unweighted L1 ablation omitting `white_patch_index` and `edge_necrosis` (`macro_f1 = 0.7869`).
- **Session 2**: Run the weighted classifier at `batch_size=256`, hit an out-of-memory failure, and overwrite the log when retrying with a smaller batch size.
- **Session 3**: Drop the 16 blurry samples to build a cleaned split `strawberry-v2` ($N=64$); the weighted classifier scores `macro_f1 = 0.9688`.
- **Session 4**: Open a new chat to draft the paper's Experiments section from files in the workspace.

Without explicit dataset versioning, drift flags, and citation boundaries, the drafting session can easily state: *"The proposed method improves macro-F1 from 0.9004 to 0.9688 (+6.84 percentage points)."*

Evaluating the unmodified baseline on `strawberry-v2` reveals the actual $2 \times 2$ picture:

| Classifier | Frozen Full Split `strawberry-v1` ($N=80$) | Cleaned Subset `strawberry-v2` ($N=64$) |
| --- | ---: | ---: |
| Unweighted centroid baseline (`centroid`) | `0.9004` (blurry subset `0.6250`) | **`0.9688`** |
| Blur-aware weighted prototype (`weighted_diagnostic`) | `0.9256` (blurry subset `0.7500`) | **`0.9688`** |
| **Matched within-split gain ($\Delta \text{macro-F1}$)** | **`+2.52` pp** | **`0.00` pp** |

Excluding the 16 blurry samples alone lifts the baseline to the exact same `0.9688`. The genuine algorithmic gain on the frozen holdout split is **`+2.52` pp** (driven by blurry-subset accuracy improving from `0.6250` to `0.7500`), not the `+6.84`-pp mirage created by subtracting across different splits. Below is how Research Ledger intercepts this failure mode step by step.

---

## 2. Natural-Language Initialization, Baseline Freezing, and Pre-Registered Thresholds

Researchers do not need to write SQL or memorize MCP parameter schemas. Inside your project directory, direct your connected AI assistant in plain language:

> Create an academic research archive for this strawberry leaf disease project in a `research-archive` subfolder and bind this workspace. Then draft formal comparison plan `plan-leaf-cls-v1`, submit proposals to freeze dataset `strawberry-v1` and protocol `proto-cls-v1`, use `macro_f1` as the primary metric, and pre-register a review threshold of `macro_f1 >= 0.85`.

In an MCP Apps host, you can also configure the archive via the **Research Archive Identity Card**, which writes `.research-ledger.json` and pins a unique `project_uuid` upon confirmation:

<p align="center"><img src="images/archive-setup-en.png" width="520" alt="First-time archive setup with the research template and workspace binding selected"></p>

*Illustrative screenshot of the plugin panel running in a simulated host with sample data; native question cards vary by client.*

### Exploratory Drafts vs. Frozen Formal Plans

1. **Agent drafts and proposes**: The agent calls `draft_plan` and submits two gated proposals (`activate_dataset_or_protocol` and `approve_experiment_plan`).
2. **Operational difference**:
   - `is_exploratory = true`: Permits rapid exploration without formal protocol-drift gates or threshold notices; outputs never automatically overwrite mainline claims.
   - `is_exploratory = false` (e.g., `plan-leaf-cls-v1`): Once frozen by human approval, any subsequent run deviating from `strawberry-v1` or `proto-cls-v1` automatically receives `drift_flags`, and any `macro_f1 < 0.85` automatically records a neutral review item.
3. **Human approval**: The researcher reviews and approves locally via `lab --root ./research-archive review --gui` (or terminal `lab review`), updating `03`, `04`, and the active pointers in `08`.

---

## 3. Running the Baseline and Programmatic Reconciliation (`reconcile --readback`)

The baseline run (`batch-baseline-centroid`) follows a deterministic ingestion pipeline:

```text
Execute evaluate_classifier.py (centroid on strawberry-v1)
          ↓
Write metrics.json + confusion_matrix.csv + run_manifest.json
          ↓
Run lab --root <archive> --expect-project <UUID> reconcile --readback batch-baseline-centroid
          ↓
Engine hashes files (SHA-256) → pins immutable ev:// URIs → records Batch (finished / pending_verify)
          ↓
Agent reads metrics.json → record_claim registers Claim (claim_status = unapproved)
```

Notice that `evidence/runs/batch-baseline-centroid/run_manifest.json` omits `manifest_sha256` and `evidence_uris`—the ledger derives them deterministically from disk bytes:

```json
{
  "batch_id": "batch-baseline-centroid",
  "plan_id": "plan-leaf-cls-v1",
  "execution_status": "finished",
  "verification_status": "pending_verify",
  "config_version": "centroid-v1",
  "dataset_ref": "strawberry-v1",
  "protocol_ref": "proto-cls-v1",
  "summary": {
    "run_name": "Euclidean centroid baseline on strawberry-v1",
    "parameters": {"model": "centroid", "distance": "l2_unweighted"},
    "results": {"accuracy": 0.9, "macro_f1": 0.9004, "blurry_subset_accuracy": 0.625},
    "timeline_group": {
      "task_title": "Baseline and method comparison",
      "group_title": "v1 frozen baseline"
    }
  },
  "artifacts": [
    {"path": "metrics.json", "evidence_id": "baseline-centroid-metrics", "visibility": "public"},
    {"path": "confusion_matrix.csv", "evidence_id": "baseline-centroid-cm", "visibility": "public"}
  ]
}
```

With `0.8.0`'s targeted `lab reconcile --readback batch-baseline-centroid`, a single local command ingests the named batch and returns its stored `manifest_sha256`, `drift: false`, and every registered public `evidence_id` and SHA-256—without pulling the full archive's evidence catalog.

**Key state separation**: Even though `execution_status = finished`, `verification_status` remains strictly `pending_verify` and the recorded `macro_f1 = 0.9004` claim starts as `unapproved`. Attempting to propose `citable` before artifact verification is rejected programmatically with `PrerequisiteError(missing=['batch_verified'])`.

---

## 4. Preserving Negative Findings, Failures, and Dataset Drift

What protects a multi-month study is rarely its single highest score; it is preserving below-threshold runs, technical crashes, and deviated splits. The next three batches exercise these exact safeguards:

### 1. Below-Threshold Ablation (`batch-ablation-l1`)

Running `l1_unweighted` (4 features: `green_ratio`, `lesion_area_pct`, `brown_spot_index`, `blur_score`; omitting `white_patch_index` and `edge_necrosis`) yields `macro_f1 = 0.7869 < 0.85`. Upon `record_claim`, the engine automatically appends a **neutral** `below_threshold_pending_review` entry to `06-failures-and-negative-findings.md`, noting that the metric fell below the pre-registered threshold without auto-declaring the method invalid.

### 2. Technical Failure Preservation (`batch-weighted-oom`)

Running `weighted_diagnostic` with `batch_size=256` triggers a simulated 8 GiB OOM error (`execution_status = failed_tech`). Reconciling via `--readback batch-weighted-oom` binds `failure.log` (`ev://weighted-oom-log`) and records the root cause in `06`, preventing subsequent sessions from repeating the same failing configuration.

### 3. Dataset Drift Interception (`batch-weighted-v2-drift`)

Evaluating `weighted_diagnostic` on the cleaned subset `strawberry-v2` ($N=64$) yields `macro_f1 = 0.9688`. Because the manifest declares `"dataset_ref": "strawberry-v2"` under a formal plan frozen to `strawberry-v1`, Research Ledger applies **record-without-promoting**:

- **Objective preservation**: The run and artifacts are retained rather than discarded, while the engine attaches `drift_flags: ["dataset_ref_mismatch(strawberry-v2!=strawberry-v1)"]` (`drift: true` in readback).
- **Comparability gate**: Comparing `batch-baseline-centroid` against `batch-weighted-v2-drift` via `review_experiments` yields `comparable_to_baseline = false` and `ranking_allowed = false`, with explicit scope reason `Dataset differs: strawberry-v1 → strawberry-v2`.
- **Promotion gate**: Even after artifact integrity is marked `verified`, attempting to promote this drifted claim to unrestricted `citable` raises `PrerequisiteError(missing=['drift_resolved_or_restricted'])`.

Before ending Session 1, the agent calls `save_discussion` to record a pending handoff note summarizing the `v2` drift and recommending a matched `batch_size=64` run on frozen `strawberry-v1` (discussions aid continuity but confer neither execution nor approval authority).

---

## 5. Closing the Chat: Resuming in a Fresh Session and Running the Matched Recovery

Close Session 1 completely, open a brand-new chat (or switch AI clients) in the same workspace, and prompt:

> Resume this workspace's research archive, confirm the project name and UUID, and report what runs have completed, which failures or dataset drifts occurred, which numbers cannot yet be cited, and what matched run should be executed next.

Without reading any prior conversation transcript, the incoming agent restores full research context deterministically:
1. `binding_resume` / `get_current_status`: Verifies `project_uuid`, active `ledger_seq`, frozen baseline (`strawberry-v1` / `proto-cls-v1`), and the pending handoff discussion.
2. `review_timeline({"handoff": true})`: Automatically partitions runs by `(plan_id, dataset_ref, protocol_ref)` into separate **`strawberry-v1`** and **`strawberry-v2`** task scopes, surfacing `1` current exception (`batch-weighted-oom`) and `2` open failures.
3. `review_experiments`: Confirms `batch-weighted-v2-drift` is non-comparable to the `v1` baseline.

The incoming session therefore avoids citing `0.9688` as a primary gain and executes the **matched recovery run** (`batch-weighted-v1-matched`):
- Evaluates `weighted_diagnostic` with active parameters `drop_blurry=False`, `blur_threshold=0.65`, and `contrast_boost=1.18` on frozen `strawberry-v1` ($N=80$), obtaining `macro_f1 = 0.9256`, `accuracy = 0.9250`, and `blurry_subset_accuracy = 0.7500`.
- Captures those resolved parameters **at the point of use** inside `evaluate_model` right before inference via `save_observation(...)` into `observation.json`, ingests via `reconcile --readback batch-weighted-v1-matched`, and runs offline consistency auditing directly via CLI:

```bash
lab --root ./tmp-strawberry-demo/research-archive lint --run-dir ./tmp-strawberry-demo/research-archive/evidence/runs/batch-weighted-v1-matched
```

The audit confirms `runtime = pass`, `runtime:dataset_ref = pass`, and `pass` across all four declared runtime parameters (`model`, `drop_blurry`, `blur_threshold`, `contrast_boost`).
- After artifact verification, `review_experiments` confirms `comparable_to_baseline = true` between `batch-baseline-centroid` and `batch-weighted-v1-matched`.

---

## 6. Human Adjudication, Manuscript Citation Audit, and Read-Only Review

### 1. Three Programmatically Enforced Guardrails and Human Sign-Off

`run_walkthrough.py` asserts three hard engine invariants directly against typed exceptions:

| Verified Invariant | Triggered Action | Engine Enforcement |
| --- | --- | --- |
| Gate 1: No promotion before verification | Propose `citable` while batch is `pending_verify` | Blocked: `PrerequisiteError` (`missing=['batch_verified']`) |
| Gate 2: No agent self-approval | Call `approve_proposal(role="agent")` | Blocked: `PermissionDeniedError` (HTTP `403`) |
| Gate 3: No unrestricted promotion on drift | Promote drifted `strawberry-v2` claim to `citable` | Blocked: `PrerequisiteError` (`missing=['drift_resolved_or_restricted']`) |

In production use, embedded agent panels render pending proposals read-only while humans adjudicate through `lab --root ./research-archive review --gui` or `lab review`:

<p align="center"><img src="images/workflow-preview-en.png" width="520" alt="Read-only proposal review card inside an agent session"></p>

*Illustrative screenshot of the read-only proposal pane using sample data; action controls unlock only on dedicated human channels.*

After adjudication (programmatically simulated in `run_walkthrough.py` for deterministic demonstration), the generated `08-current-progress.md` (`seq=31`) renders verbatim citation boundaries:

```markdown
## 3. Citable Claims in This Ledger

| Pool / Suite | Comparison | Metric | Value | Evidence | Citability | Boundary |
| --- | --- | --- | --- | --- | --- | --- |
| strawberry-v1 | centroid-baseline | macro_f1 | **0.9004 (acc=0.9000, blurry=0.6250, N=80)** | `ev://baseline-centroid-metrics` | Citable (Primary) (`citable`) | Primary citable scope |
| strawberry-v1 | weighted-diagnostic-matched | macro_f1 | **0.9256 (acc=0.9250, blurry=0.7500, N=80)** | `ev://weighted-v1-metrics` | Citable (Primary) (`citable`) | Primary citable scope |
| strawberry-v2 | weighted-diagnostic-cleaned | macro_f1 | **0.9688 (acc=0.9688, N=64 cleaned)** | `ev://weighted-v2-metrics` | Citable (Restricted) (`citable_restricted`) | Valid only on cleaned subset strawberry-v2 (N=64, 16 blurry samples excluded); must not be compared against strawberry-v1 (N=80) baselines to claim improvement. |

## 5. Batch Execution & Verification Overview

| Batch ID | Plan ID | Execution | Verification | Config | Manifest SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `batch-baseline-centroid` | `plan-leaf-cls-v1` | Finished | Verified | centroid-v1 | `...` |
| `batch-ablation-l1` | `plan-leaf-cls-v1` | Finished | Pending Verification | l1-ablation-v1 | `...` |
| `batch-weighted-oom` | `plan-leaf-cls-v1` | Execution Failed | Pending Verification | weighted-bs256-oom | `...` |
| `batch-weighted-v2-drift` ⚠ Drift | `plan-leaf-cls-v1` | Finished | Verified | weighted-v2-cleaned | `...` |
| `batch-weighted-v1-matched` | `plan-leaf-cls-v1` | Finished | Verified | weighted-v1-matched | `...` |

> Note: **1** recorded claim(s) remain Unapproved and are excluded from Section 3.
```

### 2. Manuscript Drafting and Per-Number Evidence Traceability

Prompt your drafting agent:

> Draft the Experiments results strictly from Section 3 of `08-current-progress.md`: place only `citable` claims in the main table with their backing batch and `ev://` URI; separate `citable_restricted` results with their mandatory boundary note; keep unapproved claims and failed runs strictly in an internal exclusion checklist outside the manuscript.

Separating manuscript-admissible content from internal audit items keeps citation boundaries explicit:

**(1) Manuscript Main Table (`citable` claims from Section 3 only; matched split `strawberry-v1`, $N=80$)**

| Experiment | `macro_f1` | Blurry Subset Acc. | Backing Batch & Evidence | Citation Status |
| --- | ---: | ---: | --- | --- |
| Centroid baseline (`centroid`) | `0.9004` | `0.6250` | `batch-baseline-centroid` · `ev://baseline-centroid-metrics` | `citable` |
| Weighted diagnostic (`weighted_diagnostic`) | `0.9256` (`+2.52` pp) | `0.7500` (`+12.50` pp) | `batch-weighted-v1-matched` · `ev://weighted-v1-metrics` | `citable` |

*Note: Parenthesized deltas (`+2.52` pp and `+12.50` pp) are direct arithmetic differences between two matched `citable` figures recorded in Section 3 on frozen `strawberry-v1`.*

**(2) Restricted Supplementary Observation (`citable_restricted`, listed separately with boundary note)**

- `batch-weighted-v2-drift` (`ev://weighted-v2-metrics`): `macro_f1 = 0.9688` on cleaned subset `strawberry-v2` ($N=64$, 16 blurry samples excluded). **Mandatory boundary**: reflects the non-blurry subset only; must not be compared against `strawberry-v1` baselines to claim improvement.

**(3) Internal Exclusion Checklist (excluded from manuscript main table)**

- `batch-ablation-l1` (`ev://ablation-l1-metrics`, `macro_f1 = 0.7869`): `unapproved` (below pre-registered `0.85` threshold, pending review).
- `batch-weighted-oom` (`ev://weighted-oom-log`): `failed_tech` technical failure record; no claim registered.

### 3. Atomic Formal Export and Read-Only Research Review

Export a visibility-filtered public review pack (24 SHA-256 verified files, zero in-scope conflicts, informal `notes/` physically excluded):

```bash
lab --root ./tmp-strawberry-demo/research-archive export --out ./tmp-strawberry-demo/exported-review-pack --mode formal --visibility public
```

Open the strictly read-only local review workbench to inspect tasks, verification counts, and exceptions visually:

```bash
lab --root ./tmp-strawberry-demo/research-archive review-ui --open
```

![Research Review workbench showing runs, artifact verification counts, and exceptions by task](images/review-tasks-en.png)

*Illustrative screenshot of the read-only Research Review interface using sample data.*

---

## Further Reading

- [Walkthrough Example Source & README](../examples/research-walkthrough/README.md): Synthetic CSVs, deterministic evaluator, and `run_walkthrough.py`
- [Design Philosophy & Evolution](DESIGN_PHILOSOPHY.md): Why Research Ledger evolved from structured Markdown folders to a deterministic engine
- [Engineering Verification & Benchmarks](BENCHMARKS.md): Public benchmark scripts, 9-scenario comparison data, and evidence boundaries
- [Bilingual Glossary](GLOSSARY.md) · [0.8.0 Paged Reads & Readback](READBACK.md) · [Research Review](RESEARCH_REVIEW.md)
