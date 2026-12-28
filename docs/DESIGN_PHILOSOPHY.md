# Design Philosophy and Evolution of Research Ledger

> **Experiment State Governance for Human–AI Collaborative Research: From a Structured Markdown Prototype to a Deterministic Ledger Engine**
>
> [中文版](DESIGN_PHILOSOPHY_ZH.md) · [English README](../README.md) · [Bilingual Glossary](GLOSSARY.md) · [0.8.0 Paged Reads & Readback](READBACK.md)

---

## 1. Origin: Structural Failures in AI-Assisted Research Across Sessions

Research Ledger did not begin as an abstract software architecture exercise. It emerged directly from practical problems encountered while conducting computer science research with AI coding and research agents.

Large language model (LLM) agents substantially accelerate single-session tasks—writing experiment scripts, modifying model architectures, analyzing logs, and drafting prose. Real research, however, rarely concludes within one conversation. A study unfolds over weeks or months across frequent session resets, iterative protocol changes, and sometimes multiple models or clients. Once a project enters this long-horizon, multi-session regime, a class of failure distinct from code correctness surfaces: **broken research continuity and eroding comparability of claims**.

Consider a constructed illustrative scenario. Suppose a team studies whether adding a self-verification pass improves an AI grading assistant's accuracy on student code. Just before submission, the manuscript draft reads:

> *Under identical evaluation conditions, adding self-verification improves grading accuracy from 82% to 91%.*

Auditing the underlying logs reveals:

| Configuration | Evaluation Suite | Correct Items | Accuracy |
| --- | --- | ---: | ---: |
| Baseline method | V1 (100 items) | 82 | 82% |
| Self-verification variant | V2 (300 items) | 273 | 91% |

Both logs are authentic and the arithmetic is exact, yet the comparative claim of a 9-percentage-point gain is invalid: the baseline was never evaluated on V2. The gap could stem from self-verification, from an easier item distribution in V2, or from a setting where the baseline itself would exceed 91% on V2.

This illustrates a fundamental point in AI-assisted research: **retrieving past numbers is not the same as knowing whether those numbers are comparable or admissible in a paper**. Across session resets, four recurring modes of failure compound:

1. **Cross-session handoff discontinuity**: Each new session lacks a reliable state entry point, forcing researchers to re-explain context or letting agents re-investigate settled issues and abandoned approaches.
2. **Loss of negative findings and failures**: Conversational summaries exhibit survivorship bias toward peak scores, quietly dropping technical failures, below-threshold runs, and abandoned routes.
3. **Silent drift in datasets and evaluation protocols**: Splits are cleaned, expanded, or re-scored while legacy and new metrics remain juxtaposed in the same working table.
4. **Conflation of exploratory outputs with formal claims**: Unverified exploratory numbers enter draft manuscripts without traceable links to raw artifacts or runtime conditions.

---

## 2. First Prototype: Anchoring Research in a Structured Markdown Skeleton

When we first confronted these handoff and continuity breakdowns, we did not start by building a database or MCP server. We started with the most natural intervention available to a researcher: **a disciplined set of structured Markdown files**—the earliest prototype of Research Ledger.

The design was intentionally simple. Instead of leaving study state scattered across chat transcripts and ad-hoc notes, we partitioned project artifacts by lifecycle role into numbered documents `00` through `08` (research plan, core objectives, literature, datasets and preprocessing, planned experiments, completed runs, failures and negative findings, and key decisions), anchored by a single active entry document, `08-current-progress.md`. Whenever a new agent session began, it could read `08` to resume the study rather than reconstructing context from raw chat logs.

In early-stage studies, this structured Markdown convention genuinely eased session transitions. Yet under sustained real-world use with AI agents, **four structural limits of agent-maintained plain Markdown quickly appeared**:

| Failure Mode of Pure Markdown + AI | Concrete Consequence in Ongoing Research |
| --- | --- |
| **Mechanical upkeep drains context and introduces errors** | After every run, the agent had to manually edit multiple files, copy metrics, verify paths, and refresh summary tables; in long sessions, failed runs were skipped, version tags mis-copied, or summaries left stale. |
| **Guardrails relied on soft prompt compliance** | Written instructions such as "append-only history," "do not cite unapproved numbers," or "ask a human before switching baselines" were soft conventions easily eroded by context length or attention drift. |
| **Execution facts and epistemic admissibility were conflated** | Plain Markdown tables rarely separated *whether a script finished*, *whether its artifacts were verified*, and *whether a derived claim was authorized for publication*. |
| **Fragile multi-project and offline workflows** | Across parallel studies, remote compute hosts, and multiple clients, plain files offered no archive identity verification, safe offline ingestion, or integrity-checked review-pack exports. |

In short, **a structured folder convention solved *where* information ought to live, but could not guarantee *who* performs deterministic bookkeeping reliably or *how* epistemic boundaries are enforced**.

---

## 3. Second Evolution: Automating Deterministic Bookkeeping While Preserving Human Adjudication

To remove the fragility and upkeep burden of plain Markdown while keeping the human-readable `00–08` document skeleton intact, we evolved the prototype into a two-layer system: **a zero-dependency deterministic engine (SQLite + CLI + MCP) projecting into structured Markdown views**.

This evolution established a deliberate division of labor: **software executes deterministic bookkeeping, AI agents retain exploratory autonomy within explicit boundaries, and human researchers retain sole authority over formal scientific adjudication.**

```text
Research Objective & Scope (00 / 01)
        ↓
Experiment Plan: Working Draft → Human-Frozen Specification (04)
        ↓
Frozen Dataset Version & Evaluation Protocol (03)
        ↓
Execution Record: Batch (05 / 06, reconciled programmatically)
        ↓
Immutable Raw Artifacts: ev://<id> + SHA-256 (evidence/)
        ↓
Evaluative Statement: Claim (5-Tuple Lineage + 6-State Citability)
        ↓
Independent Human Adjudication & Signed Receipt (07 / lab review)
        ↓
Generated Active View & Atomically Verified Export (08 / lab export)
```

### 1. Delegating Deterministic Bookkeeping to Programmatic Execution (Zero Extra LLM Calls)

SHA-256 hashing, run-manifest reconciliation (`lab reconcile`), immutable `ev://` artifact pinning, single-authority event ordering (`git_main_authority` or `mcp_server_authority`), read-only projection rendering (`08` and `TIMELINE.md`), and integrity-checked formal export (`lab export`) are executed deterministically in standard-library Python—requiring zero extra LLM calls and eliminating manual agent transcription.

### 2. Three-Axis State Decoupling: Separating Execution, Verification, and Citability

In scholarly writing, the exact same experimental run can underlie statements of vastly different epistemic strength:

| Candidate Manuscript Statement | Required Verification Before Admission |
| --- | --- |
| "The self-verification variant answered 273 / 300 items correctly on V2." | Verify raw output file, scoring script, and arithmetic count |
| "Self-verification improved accuracy by 9 percentage points over the baseline." | Verify identical dataset version, protocol, and settings across both runs |
| "Self-verification generally improves automated code grading." | Establish model coverage, task distribution, and generalization scope |

A single "success" checkmark allows all three statements to share the same endorsement. Aligned with the [Bilingual Glossary](GLOSSARY.md), Research Ledger decouples state into three orthogonal axes:

| Question | Field | Machine Enums | Epistemic Boundary |
| --- | --- | --- | --- |
| Did the run finish? | `execution_status` | `running`, `interrupted`, `finished`, `failed_tech` | Engineering execution outcome only; implies neither artifact integrity nor validity |
| Are artifacts verified? | `verification_status` | `pending_verify`, `verified`, `verify_failed` | Tracks integrity and condition checks; grants no manuscript citation permission |
| May the claim be cited? | `claim_status` | `unapproved`, `citable`, `citable_restricted`, `citation_hold`, `superseded`, `revoked` | Governs manuscript admissibility; restricted citations must state their boundary |

`Batch` records objective execution facts, while `Claim` records attach independent citability states keyed by a five-tuple lineage. If an upstream artifact or grading script is later found defective, downgrades or holds cascade strictly along `derived_from` edges—blocking contaminated figures from entering a manuscript without invalidating unrelated modules.

### 3. Enforcing Epistemic Boundaries in Code Rather Than Prompt Compliance

- **Server-side human approval isolation**: Default `stdio` and `agent`-token HTTP sessions hide and reject (`403 Forbidden`) all approval endpoints, rendering embedded panels strictly read-only during agent sessions. Agents submit gated proposals (`propose_gated_change`), while humans decide via dedicated human channels (`lab review --gui`, terminal `lab review`, an isolated `human_approver` HTTP token, or Git PRs), producing HMAC-SHA256 receipts bound to `content_sha256` and `grant_scope` with TOCTOU `PROPOSAL_STALE` protection.
- **Offline submission downgrade**: When an offline `outbox` or manifest submission claims `verified`, the server preserves the client's original declaration for auditability while deterministically downgrading authoritative verification status to `pending_verify`. Newly recorded claims always start as `unapproved`.
- **Non-blocking drift recording and neutral thresholds**: Exploratory runs that diverge from a frozen dataset, protocol, or metric list are not discarded; the engine attaches explicit `drift_flags` so the sunk-cost run remains traceable while blocking unexamined promotion to unrestricted `citable` status. Runs below pre-registered thresholds emit the neutral state `below_threshold_pending_review` rather than automatically declaring a method invalid.

### 4. Deliberate System Scope: Governance Layer, Not Multi-Agent Orchestration

Alongside human–program boundaries, we drew a firm architectural boundary around system scope: **Research Ledger governs experiment state and evidence provenance across sessions; it does not orchestrate multi-agent task assignment or compute scheduling.**

Even a solo researcher running zero concurrent agents faces dataset drift, vanished negative results, and unverifiable paper numbers. Conversely, multi-agent orchestration frameworks focus on worktree isolation, task queuing, and GPU allocation rather than comparability or citation permissions:

| Shared Research Scenario | Multi-Agent Orchestration Concerns | Research Ledger (Governance Layer) Concerns |
| --- | --- | --- |
| Multiple agents running experiments concurrently | How to partition tasks, isolate working trees, and schedule compute? | Which dataset and protocol version did each run use, and do they form a valid comparison? |
| A run fails mid-execution | Which worker retries, and should downstream jobs block? | Which immutable artifacts survived, what is the attribution, and which outputs are inadmissible? |
| A new session or collaborator takes over | How to restore execution topology and resume queued jobs? | Which baseline is active, which conflicts remain open, and which claims are authorized for citation? |

Likewise, the ledger deliberately avoids prescribing one mandatory diagnostic sequence for agents: models remain free to inspect data or code in whatever order the evidence warrants, provided they do not silently alter the conditions defining a frozen comparison.

---

## 4. Third Evolution: Scaling Pains in Real Multi-Client, Long-Horizon Studies (v0.4 – v0.6.1)

Once the core engine entered sustained day-to-day use, growth in project duration, client diversity, and artifact volume exposed three further engineering problems that shaped `v0.4` through `v0.6.1`:

1. **Divergent needs between academic research and software iteration (`v0.4.1`–`v0.4.2`)**: Personal software and tool-engineering projects also need reproducible validation records and human sign-off without academic literature or blind-review scaffolding. We therefore introduced the lightweight `personal-dev` profile on the same engine, along with `validation_scope` tags separating test coverage (automated, simulated, real device, etc.) from formal approval.
2. **Global review across dozens of runs and isolation of fleeting notes (`v0.5.0` & `0.5.1`)**: As histories grew, linear text tables made it hard to trace roadmap branches, grouped retries, and open exceptions—while mixing informal multi-AI ideas into the formal ledger risked contaminating official evidence. We added the strictly read-only **Research Review** workbench (roadmap evolution, experiment comparison, timeline replay, task/group `handoff` summaries, and ambiguous-case `history_preview` confirmed locally by humans) and physically isolated informal excerpts in opt-in **Field Notes** (`notes/`), which never enter `08`, `TIMELINE.md`, or formal exports.
3. **Multi-client setup, cross-project safety, and audit deliverables (`v0.6.0`–`v0.6.1`)**: Supporting Codex, Antigravity, and other MCP clients prompted MIT relicensing, managed installers, and explicit `project_uuid` workspace binding to prevent silent cross-project writes. `v0.6.1` further hardened offline downgrade checks, `drift_flags` gates, environment snapshots, and visibility-filtered atomic review-pack exports.

---

## 5. Fourth Evolution: When the Governance Tool Itself Becomes Cognitive Overhead (v0.7.0 – v0.8.0)

By `v0.6.1`, the governance boundaries were technically robust—yet prolonged use exposed an ironic tension:

> **A governance tool built to relieve cross-session friction and safeguard rigor can itself become a source of substantial fixed context overhead, redundant tool calls, and procedural drag on the AI agent.**

When an agent spends significant context reading duplicated rules across multiple files, ingesting linearly expanding full histories, or pulling an entire evidence catalog just to verify five new outputs, the tool undermines the workflow it is meant to support.

After `v0.6.1`, a static read-only burden audit surfaced three structural bottlenecks: (1) default `get_current_status` responses expanded linearly with batch count while duplicating `discussions` across Markdown and JSON fields; (2) overlapping rules were repeated across repository `AGENTS.md`, plugin rules, and `SKILL.md`; and (3) routine experiment closeouts required unnecessarily long readback sequences.

Rather than trimming guidance by intuition, we created a separate research archive—physically isolated from the product codebase—to **study Research Ledger itself empirically**, decomposing fixed context footprint, historical scaling, rule deduplication under safety checks, programmatic consistency auditing, and cross-session handoff costs. This self-audit distilled four enduring design principles:

1. **Preserve exploratory autonomy**: Do not hard-code a single troubleshooting path where the model can reason over actual evidence;
2. **Keep deterministic bookkeeping programmatic**: Delegate hashing, reconciliation, and explicit version checks to scripts while leaving ambiguous attribution to humans;
3. **Load context on demand without hiding risk**: Separate discovery, handoff, and forensic inspection; compaction must never suppress open conflicts, exception counts, or citation limits;
4. **Enforce epistemic boundaries in code**: Archive identity, approval isolation, offline downgrade, and export filtering operate at technical boundaries rather than relying on prompt adherence.

Every proposed rule or required field is now vetted against three admission questions: **Can software derive it from existing artifacts? If omitted now, can it be reconstructed later? What is the epistemic cost of an error at this boundary?**

Guided by this discipline, `v0.7.0` and `v0.8.0` focused consecutively on systematic overhead reduction:

| Release | Evolution Stage | Core Problem Addressed & Key Changes |
| --- | --- | --- |
| `v0.2.1` | Core engine launch | Upgraded the `00–08` Markdown prototype to a SQLite event ledger + MCP server with anti-self-approval boundaries |
| `v0.4.1`–`v0.4.2` | Engineering profile refinement | Added `validation_scope` in `personal-dev` to distinguish coverage from approval; fixed Windows UTF-8 desktop path output |
| `v0.5.0` (incl. `0.5.1`) | Long-history review & handoff | Added strictly read-only Research Review, task/group views, `handoff` summaries, and human-confirmed `history_preview` |
| `v0.6.0` | Open distribution & clients | Relicensed under MIT, refined CS research workflows, added managed client installers, and published to PyPI / MCP Registry |
| `v0.6.1` | Governance hardening | Hardened offline `outbox` downgrade, `drift_flags` gates, environment snapshots, and scoped reviewer exports |
| `v0.7.0` | First overhead-reduction pass | Added `brief` view for repeated runs; switched new managed installs to default `--mode core` (34 → 23 default tools, keeping Field Notes and Research Review opt-in); compacted guidance; added optional offline `lab lint` |
| `v0.8.0` | Scaling heterogeneous histories | Added paged `get_current_status(view="window")` and `attention_only=true`, paged `list_evidence(view="summary")`, cross-layer rule deduplication, and targeted local public batch readback (`lab reconcile --readback`) |

---

## 6. Scope of Current Evidence and Open Empirical Questions

Treating our own tool as an object of study requires strict honesty about what current evidence establishes and what remains open:

- **Supported by implementation, automated tests, and offline measurements**: Deterministic tests confirm that archive identity checks, immutable evidence pinning, server-side approval isolation, and citation status boundaries operate as specified. Scripted offline comparisons show that `v0.7.0` and `v0.8.0` reduce static rule footprint and local scripted workflow token volume under targeted regimes—especially long heterogeneous histories and high-artifact archives. Those same measurements also delineate clear limits: upgrading without adopting the newer views or readback paths yields minimal call savings; short histories gain little from windowing; and exhaustively paging through hundreds of historical failures can exceed a compressed `brief` view.
- **Not yet proven (open empirical questions)**: We have not yet established through independent controlled live-model studies whether Research Ledger achieves lower net token cost than carefully maintained plain Markdown handoff notes across all project scales, reduces real-world API billing, measurably lowers manuscript citation error rates in end-to-end writing, or improves overall human researcher productivity. Answering these questions requires paired, leak-resistant, independently audited experiments rather than extrapolation from functional tests or offline scripted counts.

---

## 7. Further Reading

- [End-to-End Research Walkthrough](RESEARCH_WALKTHROUGH.md): Full multi-session workflow on a reproducible synthetic benchmark
- [Engineering Verification & Benchmarks](BENCHMARKS.md): Reproducible `v0.6.1`–`v0.8.0` offline metrics, counterexamples, and open questions
- [English README](../README.md): Product overview, quick start, and multi-client support matrix
- [5-Minute Tutorial](TUTORIAL.md): Minimal end-to-end walkthrough of the core ledger and optional extensions
- [Bilingual Glossary](GLOSSARY.md): Complete machine enums, field definitions, and bilingual terminology reference
- [0.8.0 Paged Reads & Readback](READBACK.md): Operational boundaries for `window`, `summary`, and `--readback`
- [Research Review](RESEARCH_REVIEW.md) · [Runtime Audit (ZH)](RUNTIME_AUDIT_ZH.md) · [Handoff Summary Benchmark](HANDOFF_BENCHMARK.md)
