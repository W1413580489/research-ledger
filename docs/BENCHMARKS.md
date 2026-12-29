# Research Ledger Engineering Verification & Offline Benchmarks (v0.8.0)

> **Cross-version comparisons use official Git tags. Measurements run offline without LLM calls or private data. Section 5 also reports a same-environment rerun and separate fault checks.**
>
> [中文版](BENCHMARKS_ZH.md) · [Design Philosophy & Evolution](DESIGN_PHILOSOPHY.md) · [End-to-End Walkthrough](RESEARCH_WALKTHROUGH.md) · [Benchmark Script](../examples/benchmark_080.py)

---

## 1. Methodology, Environment, and Counting Boundaries

This report documents the **offline engineering overhead, historical scaling behavior, and operational trade-offs** of Research Ledger across official releases `v0.6.1`, `v0.7.0`, and `v0.8.0`.

- **Environment**: Windows, Python `3.12.7`, `tiktoken 0.14.0` (`o200k_base`, `encode_ordinary`). When `tiktoken` is unavailable, under `python -S`, or with `--bytes-only`, the parent and all subprocesses uniformly switch to UTF-8 byte counts to prevent mixed units.
- **Release baselines**: Under `--compare-tags`, the script explicitly extracts official Git tags `v0.6.1`, `v0.7.0`, and `v0.8.0` via `git archive` into isolated temporary directories for all measurements (without `--compare-tags`, the working tree is labeled `current_checkout` rather than a release tag).
- **Counting convention**: Markdown rules and skill templates are tokenized from raw UTF-8 text; MCP tool definitions, status payloads, and CLI JSON responses are tokenized from compact JSON (`separators=(",", ":")`). **Counts across distinct categories (static guidance, tool schemas, single responses) must not be summed directly to predict real API bills.**
- **Dynamic variance note**: Static file and tool-schema counts reproduce exactly. Dynamic responses may contain runtime-generated identifiers, timestamps, and temporary paths, so token counts can vary slightly across repeated runs. This report records one measured run in the specified environment; independent reproductions should verify result equivalence, per-file SHA-256 checks, call counts, and direction of change alongside raw totals.

### Optional reproduction

Everyday use requires no script or tokenizer. The [benchmark script](https://raw.githubusercontent.com/W1413580489/research-ledger/497ea56de77c0423ead3d6d410a962ee5332c932/examples/benchmark_080.py) arrived in documentation commit `497ea56` after the v0.8.0 release. The wheel omits it. If you already have a source checkout, you can download just the script to `examples/benchmark_080.py` in that checkout. It locates the source relative to its own directory. Cross-version runs also require local Git tags `v0.6.1`, `v0.7.0`, and `v0.8.0`. Use a separate checkout and Python 3.12.7 to match this run.

For a standard-library byte count from a fresh clone, run the following commands.

~~~bash
git clone https://github.com/W1413580489/research-ledger.git
cd research-ledger
git checkout --detach 497ea56de77c0423ead3d6d410a962ee5332c932
git fetch --tags
python -S examples/benchmark_080.py --compare-tags --out bytes.json
~~~

For token counts, run these commands in a dedicated virtual environment from the same directory. Initial dependency and vocabulary downloads may need network access. Measurements can run offline once the vocabulary is cached.

~~~bash
python -m pip install tiktoken==0.14.0
python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
python examples/benchmark_080.py --compare-tags --out tokens.json
~~~

Keep Python assertions enabled (omit `-O` and leave `PYTHONOPTIMIZE` unset). Check `environment.metric_unit` and `source_mode`. Without `--compare-tags`, the script uses the current checkout’s legacy commands as its baseline. Those percentages are not directly comparable to Section 5.

---

## 2. Static Guidance & Tool-Surface Evolution (v0.6.1 → v0.7.0 → v0.8.0)

Offline `o200k_base` token counts across official release tags (`tools/list` measured under `role="agent"`, where approval endpoints are hidden):

| Measured Artifact | `v0.6.1` | `v0.7.0` | `v0.8.0` | Change (`v0.6.1 → v0.8.0`) |
| --- | ---: | ---: | ---: | ---: |
| Primary skill (`SKILL.md`) | 1,874 | 1,255 | **932** | `-50.27%` |
| Plugin resident rule (Antigravity `AGENTS.md`) | 485 | 137 | **115** | `-76.29%` |
| Generated ZH `academic-research` `AGENTS.md` | 707 | 253 | **213** | `-69.87%` |
| Generated ZH `personal-dev` `AGENTS.md` | 721 | 284 | **244** | `-66.16%` |
| Generated EN `academic-research` `AGENTS.md` | 536 | 204 | **179** | `-66.60%` |
| Generated EN `personal-dev` `AGENTS.md` | 549 | 226 | **201** | `-63.39%` |
| **Combined ZH `academic-research` + `SKILL.md`** | **2,581** | **1,508** | **1,145** | **`-55.64%`** |
| On-demand parameter reference (`references/tools.md`) | 1,762 | 1,531 | 1,889 | **`+7.21%`** *(see trade-offs)* |
| On-demand workflow reference (`references/workflow.md`) | 1,136 | 1,119 | 1,119 | `-1.50%` |
| Fixed-root `core` tool schemas (13 tools) | 2,059 | 2,091 | 2,233 | **`+8.45%`** |
| Multi-project `core` tool schemas (20 tools, new default) | 3,018 | 3,051 | 3,193 | **`+5.80%`** |
| Multi-project `full + review` tool schemas (31 tools) | 4,862 | 4,895 | 5,037 | **`+3.60%`** |

### Key Findings and Trade-Offs

1. **Substantial reduction in resident guidance**: Combined Chinese research rules plus `SKILL.md` fell from `2,581` to `1,145` tokens (`-55.64%`); plugin resident rules dropped `76.29%`.
2. **Smaller default tool surface**: Starting in `v0.7.0`, new managed installs (Codex / Antigravity) default to `--mode core` (20 agent-visible tools, `3,193` tokens in `v0.8.0`) rather than `full + review` (31 tools, `5,037` tokens), cutting default tool-schema tokens by `36.61%` (`-1,844` tokens).
3. **Explicit static cost of new parameters**: Adding `window`, `summary`, and `--readback` options increased same-mode tool schemas by `142` tokens (`3,051 → 3,193`) and expanded the on-demand `references/tools.md` by `358` tokens (`1,531 → 1,889`). On tiny single-run tasks, schema growth can offset small response savings.

---

## 3. Historical Progress-View Scaling (10 to 10,000 Batches)

Measured through real SQLite storage and the `LedgerMCPServer` `get_current_status` dispatcher (`o200k_base` tokens):

| Batches | Homogeneous (`full` / `brief` / `window` p.1) | Heterogeneous (`full` / `brief` / `window` p.1) | Mixed 5% Tech Failures (`full` / `brief` / `window` p.1 / all failure pages) |
| ---: | ---: | ---: | ---: |
| 10 | 805 / **489** / 881 | 804 / **804** / 880 | 806 / **564** / 884 / 576 (1 page, 1 fail) |
| 100 | 3,862 / **483** / 880 | 3,863 / 3,863 / **881** | 3,859 / **697** / 881 / 709 (1 page, 5 fails) |
| 1,000 | 34,465 / **485** / 885 | 34,465 / 34,465 / **885** | 34,462 / 2,220 / **883** / 2,245 (1 page, 50 fails) |
| 10,000 | 340,462 / **480** / 882 | 340,465 / 340,465 / **885** | 340,465 / **17,532** / 888 / **19,715** (5 pages, 500 fails) |

### Operational Boundaries and Counterexamples

- **Heterogeneous long histories**: `brief` cannot merge distinct results and scales linearly (`340,465` tokens at 10,000 batches), whereas `window` page 1 returns the latest 10 runs plus global attention/pending counts in `~880–888` tokens (`-99.74%` vs. 10,000-batch `brief`). **Crucially, page 1 reads recent runs only—it is not a 99.7% reduction in reading complete history.**
- **Counterexample 1 (short histories)**: At 10 batches, `window` page 1 (`880` tokens) costs `+9.45%` more than `brief` (`804` tokens) due to paging metadata.
- **Counterexample 2 (homogeneous repeated runs)**: `brief` (`480–489` tokens) consistently beats `window` (`880–885` tokens).
- **Counterexample 3 (exhaustive failure paging)**: Recovering all 500 technical failures across 10,000 batches via 5 pages of `window(attention_only=true, limit=100)` totals **`19,715` tokens**, exceeding single-call `brief` (`17,532` tokens, `+12.45%`). Prefer `brief` when inspecting all exceptions or homogeneous batches at once.

---

## 4. Evidence Ingestion & Hash Verification Scaling (1 to 100 Files + Dense Archive)

Comparing three local public-evidence verification paths (all verifying exact `evidence_id` and full 64-hex SHA-256 digests):

| Scenario (Old + New Files) | Legacy Full (`reconcile` + `list_evidence(full)`, 2 calls) | Paged Summary (`--summary` + `list_evidence(summary, limit=100)`) | Targeted Readback (`reconcile --readback`, 1 call) | Readback + `brief` Refresh (2 calls) |
| --- | ---: | ---: | ---: | ---: |
| `0 + 1` | 387 | 183 (2 calls, `-52.71%`) | **167** (`-56.85%`) | **686** (`+77.26%`) |
| `0 + 5` | 1,713 | 451 (2 calls, `-73.67%`) | **386** (`-77.47%`) | 903 (`-47.29%`) |
| `0 + 20` | 6,736 | 1,436 (2 calls, `-78.68%`) | **1,238** (`-81.62%`) | 1,754 (`-73.96%`) |
| `0 + 100` | 33,611 | 6,714 (2 calls, `-80.02%`) | **5,799** (`-82.75%`) | 6,316 (`-81.21%`) |
| **`100 + 5` (dense archive)** | **19,673** | 7,064 (3 calls, `-64.09%`) | **386** (`-98.04%`) | **935** (`-95.25%`) |

### Scope and Counterexamples

- **Strongest regime**: In archives with many prior artifacts (`100` old + `5` new), `reconcile --readback` ingests and verifies only the named batch in one call (`19,673 → 386` tokens, `-98.04%`).
- **Counterexample**: For a single new file (`0 + 1`), adding a `brief` status refresh raises total response tokens (`686`) above the legacy full path (`387`).
- **Constraints**: `--readback` applies strictly to local `pending_verify` manifests with public artifacts; it does not support remote HTTP mode, does not grant approval, and requires a separate status query when checking global conflicts or discussions (see [READBACK.md](READBACK.md)).

---

## 5. End-to-End 9-Scenario Local CLI Comparison (Official `v0.7.0` vs. `v0.8.0`)

Across 9 synthetic research scenarios, each path executes an identical two-session handoff workflow through the real `lab` CLI (identity & status check → plan lookup/draft → run & hash verification → unapproved claim registration → `review_experiments` → handoff discussion → Session 2 verification & evidence slice read). Totals sum **2× (`AGENTS.md` + `SKILL.md`) + 1× `tools.md` + normalized CLI requests + compact JSON responses**.

Four paths are reported side by side to avoid cherry-picking:
- **`A` (official `v0.7.0`)**: Standard `v0.7.0` path;
- **`L` (`v0.8.0` legacy commands)**: Upgrading to `v0.8.0` while continuing to invoke older commands;
- **`D` (`v0.8.0` optimized)**: Selecting `window` / `brief` / `--readback` by task shape;
- **`E` (`v0.8.0` conservative refresh)**: Same as `D`, plus an extra global status refresh before recording the claim.

| Scenario (Old Batches / Old Files / New Files) | `A` (`v0.7.0`) | `L` (`v0.8.0` Legacy) | `D` (`v0.8.0` Opt) | `E` (`v0.8.0` Refresh) | `A → D` | `A → E` | Calls `A/L/D/E` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| Small (`0 / 0 / 1`) | 10,042 | 9,695 (`-3.46%`) | **8,851** | 9,408 | `-11.86%` | `-6.31%` | `15 / 15 / 13 / 14` |
| Usual (`10 / 5 / 5`) | 13,648 | 13,237 (`-3.01%`) | **10,330** | 11,035 | `-24.31%` | `-19.15%` | `15 / 15 / 13 / 14` |
| Repeat (`100 / 0 / 5`) | 12,664 | 12,288 (`-2.97%`) | **10,194** | 10,853 | `-19.50%` | `-14.30%` | `15 / 15 / 13 / 14` |
| Unique (`100 / 0 / 5`) | 22,977 | 22,643 (`-1.45%`) | **10,954** | 11,981 | `-52.33%` | `-47.86%` | `15 / 15 / 13 / 14` |
| Alerts (`100 / 0 / 5`) | 22,937 | 22,592 (`-1.50%`) | **12,743** | 13,725 | `-44.44%` | `-40.16%` | **`15 / 15 / 15 / 16`** |
| Archive (`10 / 105 / 5`) | 30,710 | 30,335 (`-1.22%`) | **10,321** | 11,062 | `-66.39%` | `-63.98%` | `15 / 15 / 13 / 14` |
| Many (`0 / 0 / 101`) | 67,089 | 66,703 (`-0.58%`) | **37,896** | 38,480 | `-43.51%` | `-42.64%` | `15 / 15 / 13 / 14` |
| Full audit (`100 / 5 / 5`) | 23,994 | 23,644 (`-1.46%`) | **17,258** | 21,465 | `-28.07%` | `-10.54%` | `15 / 15 / 13 / 14` |
| Retry (`10 / 5 / 5` + fail log) | 15,839 | 15,453 (`-2.44%`) | **12,348** | 13,109 | `-22.04%` | `-17.24%` | `15 / 15 / 13 / 14` |
| **9-Scenario Total** | **219,900** | **216,590** (`-1.51%`) | **130,895** | **141,118** | **`-40.48%`** | **`-35.83%`** | **`135 / 135 / 119 / 128`** |

### Aggregates and Threats to Validity

| Summary Metric (`v0.8.0` vs. Official `v0.7.0`) | Optimized `D` | Conservative Refresh `E` | Legacy Commands `L` |
| --- | ---: | ---: | ---: |
| Median per-scenario token reduction | **`-28.07%`** | `-19.15%` | `-1.50%` |
| Combined 9-scenario token reduction | **`-40.48%`** | `-35.83%` | `-1.51%` |
| Total CLI call count change | **`-11.85%`** (`135 → 119`) | `-5.19%` (`135 → 128`) | `0.00%` (`135 → 135`) |
| Key-field & SHA-256 equivalence | **`9 / 9`** | **`9 / 9`** | **`9 / 9`** |

Three critical caveats apply:
1. **Upgrading alone barely changes call overhead**: Keeping legacy commands on `v0.8.0` (`L`) yields `0%` call reduction and only `-1.51%` total tokens (almost entirely from shorter guidance text).
2. **Scripted path selection**: The harness selects `window` / `brief` / `--readback` knowing each scenario's structure; this does **not** prove an autonomous LLM will pick the optimal path reliably without guidance.
3. **Call-count trade-off on alert audits**: In the `alerts` scenario, `D` matches `v0.7.0` (`15 → 15` calls), whereas conservative refresh `E` requires one extra call (`15 → 16`).

### Same-environment rerun and fault checks

The 2026-12-29 rerun used the environment in Section 1 and the same nine scenarios. The two runs do not constitute 18 independent samples. [Token JSON](benchmarks/v0.8.0/tokens.json) · [UTF-8 bytes JSON](benchmarks/v0.8.0/bytes.json)

| Metric | Original | Rerun |
|---|---:|---:|
| A / D total tokens | 219,900 / 130,895 | 219,677 / 130,896 |
| D aggregate reduction | 40.48% | 40.41% |
| D median reduction | 28.07% | 27.95% |
| A / L / D / E calls | 135 / 135 / 119 / 128 | 135 / 135 / 119 / 128 |
| Matching selected fields and target evidence hashes | 9/9 | 9/9 |

- **Hash checks**. Four separate fault injections changed only the last digit of one SHA-256 in memory before comparison, preserving IDs and counts. Assertions caught all four changes across full listing, pagination, targeted readback and the extra file `extra-ev-001` in D’s `usual` scenario. This checks detection of those specific mismatches in the benchmark. The standard commands do not inject faults.
- **Units**. An additional current-checkout run with `python examples/benchmark_080.py --bytes-only` matched the tagged `python -S` run for document, request, response and total bytes and call counts across all nine scenarios on the shared L, D and E paths. Token fields were null in both byte modes. The two JSON files above cover only the tagged reruns. Compare bytes and tokens separately.

---

## 6. Timeline Handoff Summary Benchmark (`review_timeline`)

Measured independently via [examples/measure_handoff.py](../examples/measure_handoff.py) (detailed notes in [HANDOFF_BENCHMARK.md](HANDOFF_BENCHMARK.md)) on `v0.8.0` (`o200k_base` text tokens):

| Synthetic Archive Shape | Full Replay (`full`) | Grouped Index (`grouped`) | All-Tasks Handoff (`handoff`) | Single Task (`task-0`) |
| --- | ---: | ---: | ---: | ---: |
| 167 runs (5 tasks, 150 tagged + 17 ungrouped) | 61,447 | 9,680 | **1,192** (`-98.06%` vs. full; `-87.69%` vs. grouped) | 265 |
| 30 runs (30 tasks, 1 run per task) | 12,984 | 5,132 | **4,591** (`-64.64%` vs. full; `-10.54%` vs. grouped) | 216 |

Task density governs savings: dense task histories compress sharply, while one-run-per-task histories reduce `grouped` text by only `10.54%`.

---

## 7. What Current Evidence Establishes — and What We Have Not Proven Yet

For an open-source research governance tool, distinguishing verified engineering behavior from open scientific hypotheses is essential:

| Claim / Hypothesis | Evidence Status | Basis and Boundary |
| --- | :---: | --- |
| Deterministically logs runs, failures, and immutable SHA-256 artifacts | ✅ **Supported** | Automated acceptance suite (`pytest`) and [reproducible walkthrough](../examples/research-walkthrough/README.md) |
| Enforces server-side anti-self-approval, verification gates, and drift gates | ✅ **Supported** | Typed domain tests (`403` / `PrerequisiteError`) and reproducible walkthrough assertions |
| Reduces static guidance footprint and scripted read tokens in long/dense archives | ✅ **Offline benchmark** | Independently reproducible via [examples/benchmark_080.py](../examples/benchmark_080.py) on official release tags, with explicit counterexamples |
| Uses fewer net tokens than well-maintained plain Markdown in live LLM sessions | ⏳ **Not yet proven** | Requires controlled live-model paired studies; static/scripted counts do not establish net end-to-end cost |
| Reduces real-world LLM API billing in ongoing studies | ⏳ **Not yet proven** | Offline counts exclude prompt caching, resends, autonomous re-lookups, and error recovery |
| Measurably reduces manuscript citation error rates in real papers | ⏳ **Not yet proven** | Requires leak-resistant, independently blind-rated empirical evaluation |
| Improves overall human researcher productivity or manuscript quality | ⏳ **Not yet proven** | Human review and adjudication time have not yet been evaluated in controlled user studies |

The unproven items above remain active subjects of controlled empirical research in a separate research archive. Future findings will be reported openly regardless of whether they confirm, qualify, or falsify current design assumptions.
