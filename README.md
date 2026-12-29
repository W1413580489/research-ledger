<div align="center">

# Research Ledger

**Experiment management and evidence tracking for computer science research**

Which dataset, run, and raw output support a number in your paper? Work with AI assistants to plan comparisons, track runs locally, and check the evidence behind each claim before citing it.

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![GitHub Release](https://img.shields.io/github/v/release/W1413580489/research-ledger)](https://github.com/W1413580489/research-ledger/releases/latest)
[![PyPI](https://img.shields.io/pypi/v/research-ledger)](https://pypi.org/project/research-ledger/)
[![MCP Registry](https://img.shields.io/badge/MCP-Registry-2563EB)](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.W1413580489%2Fresearch-ledger/versions/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981)](LICENSE)

**Core Guides**: [Website](https://w1413580489.github.io/research-ledger/) · [中文文档](README_ZH.md) · [5-Min Tutorial](docs/TUTORIAL.md) · [Research Walkthrough](docs/RESEARCH_WALKTHROUGH.md) · [Design & Evolution](docs/DESIGN_PHILOSOPHY.md) · [Benchmarks](docs/BENCHMARKS.md) · [Install & Diagnostics](docs/INSTALL.md)

**Extensions & Advanced**: [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Migration Guide](docs/MIGRATION.md) · [Bilingual Glossary](docs/GLOSSARY.md) · [Research Review](docs/RESEARCH_REVIEW.md) · [Field Notes](docs/FIELD_NOTES.md) · [Groups & Reuse](docs/GROUPS.md) · [Runtime Audit (ZH)](docs/RUNTIME_AUDIT_ZH.md) · [Agent Workflow](src/research_ledger/data/templates/references/workflow.md)

</div>

<!-- mcp-name: io.github.W1413580489/research-ledger -->

---

## Why Use Research Ledger?

A baseline may use an older test set. A rerun may cover only a subset. Before comparing two scores, check which runs used the same conditions.

- **Trace every claim** back to its run, comparison, metric, evidence version, and citation limits (`citable`, `citable_restricted`, `citation_hold`, or `unapproved`).
- **Resume studies with less repetition** from current objectives, discussions, and open conflicts, inspecting failed runs and plan history on demand.
- **Track engineering validation** with `--profile personal-dev` on the same engine, separating run outcomes, artifact checks, and human decisions.

![From experiment design to a human citation decision](docs/images/lifecycle-flow-en.svg)

| What would you like to explore? | Recommended guide |
| --- | --- |
| Quick install and minimal workflow | [5-Minute Tutorial](docs/TUTORIAL.md) |
| Full multi-session research lifecycle | [End-to-End Research Walkthrough](docs/RESEARCH_WALKTHROUGH.md) · [Zero-GPU Runnable Example](examples/research-walkthrough/README.md) |
| Why move beyond agent-maintained Markdown | [Design Philosophy & Evolution](docs/DESIGN_PHILOSOPHY.md) |
| Reproducible offline benchmarks & open questions | [Engineering Verification & Benchmarks](docs/BENCHMARKS.md) |

---

## Quick Start

> New to Research Ledger? Follow the [5-Minute Tutorial](docs/TUTORIAL.md) for a step-by-step walkthrough of both the core ledger and optional extensions.

### Step 1: Install and Connect a Client

**[Download the latest release on GitHub](https://github.com/W1413580489/research-ledger/releases/latest)**

Use Python 3.11 or later. This command installs **0.8.0** directly from GitHub. No prior PyPI install is needed.

```bash
python -m pip install -U https://github.com/W1413580489/research-ledger/releases/download/v0.8.0/research_ledger-0.8.0-py3-none-any.whl
```

Run `lab version` to confirm `0.8.0`, then **run only the command for your client**.

**Codex**

```bash
lab install codex
```

**Antigravity**

```bash
lab install antigravity
```

> New installs default to core. For Field Notes and Research Review, append `--mode full` to the client install command. Restart your client after installation. See [installation and upgrades](docs/INSTALL.md).

<details>
<summary>Other MCP clients / Upgrading from earlier versions</summary>

**Other MCP Clients (Claude Code / Cursor / TRAE / generic)**

- Full mode:
  ```json
  {"mcpServers":{"research-ledger":{"command":"research-ledger","args":[]}}}
  ```
- Core mode only: set `command` to `research-ledger-mcp` and `args` to `["--multi-project", "--mode", "core"]`.

**Upgrading from Earlier Versions**

- Managed upgrades keep the previously installed mode unless changed explicitly (for example, `lab upgrade codex --mode core` or `lab upgrade antigravity --mode core`).
- **Existing archives require no migration.** If an older archive's `AGENTS.md` still mandates reading full timelines or logging every routine check as a separate claim, compare it with a fresh archive of the same profile before merging: reuse one status response for identity and progress, consult history on demand, and keep custom rules, permissions, and citation boundaries.

</details>

### Step 2: Create or Resume an Archive

With the multi-project MCP server and Research Ledger skill enabled, open your project folder and ask:

> Create a research archive for this project called "Strawberry lesion study."

The assistant asks only for missing details. Use the host's question cards if available, or reply in text: "Create a `research-archive` subfolder and bind this workspace." If you already have an archive, ask to resume it instead.

In an MCP Apps host, you can also open a plugin panel and use the **Research Archive Identity Card** (when both paths point to the same folder as shown, the English panel creates a `research-archive` subfolder for research or `project-archive` for engineering):

<p align="center"><img src="docs/images/archive-setup-en.png" width="520" alt="First-time archive setup with the research template and workspace binding selected"></p>

*Screenshot of the plugin running in Edge with a simulated host and sample data. Native question cards vary by client and mode.*

- **Workspace binding (default)**: Writes `.research-ledger.json` after confirmation. Reopen the original workspace in a new chat to auto-resume and verify the project name and UUID.
- **Current session only**: Useful for temporary cross-project checks (requires a reliable session ID); leaves workspace associations unchanged while keeping created files on disk.
- **Handoffs & group reuse**: For long histories, start with [Task Handoff](docs/RESEARCH_REVIEW.md#task-handoff) (`review_timeline({"handoff":true})`). Before tagging new runs, [look up and reuse groups](docs/GROUPS.md) via `get_plan(include_groups=true)`. Use [History preview](docs/RESEARCH_REVIEW.md#history-preview) to review and locally confirm or undo links for older runs.

[First-time setup and resume](docs/TUTORIAL.md) · [Client compatibility](docs/CLIENT_SETUP.md#desktop-client-compatibility) · [Parameters](src/research_ledger/data/templates/references/tools.md) · [Examples](src/research_ledger/data/templates/references/examples.md)

### Step 3: CLI Initialization & Daily Commands

> Use a **new empty folder** to avoid overwriting existing `README.md` and `AGENTS.md` files. For an existing archive, verify its identity with `lab --root ./my-study status`; for existing repositories, see the [Migration Guide](docs/MIGRATION.md).

<details>
<summary>Expand full CLI workflow (init / auth / setup / review / reconcile / lint / export / HTTP server)</summary>

```bash
# 1. Initialize a project (use --profile personal-dev for software projects; --lang zh for Chinese)
lab --root ./my-study init \
  --name "Sample Benchmark Study" \
  --objective "Evaluate evidence-grounded verification under fixed budgets" \
  --plan "Stage 1 freeze suite -> Stage 2 run batches -> Stage 3 adjudicate & export" \
  --profile academic-research \
  --authority git_main_authority \
  --lang en

# 2. Generate per-role MCP auth tokens & HMAC approval signing key (gitignored automatically)
lab --root ./my-study auth init

# 3. Interactive setup wizard: choose language (en/zh), optional extensions, and AI client
lab --root ./my-study setup
# Or generate a client config directly (defaults to --mode core):
# lab --root ./my-study setup-client codex --transport stdio --lang en --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang en --with-notes --with-review

# 4. Human approval: open the local desktop review window (recommended) or terminal TUI (local / --remote)
lab --root ./my-study review --gui
# lab --root ./my-study review

# 5. Reconcile manifests locally or over HTTP (auto-uploads <=20MB, registers >20MB local_only)
lab --root ./my-study reconcile
# lab --root ./my-study reconcile --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"
# lab --root ./my-study evidence push <evidence_id> <raw_file> --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"

# 6. Optional offline consistency check (compare plan, manifest, and runtime observation)
lab --root ./my-study --expect-project <UUID> lint --run-dir evidence/runs/trial-01

# 7. Export a scoped, visibility-filtered, atomically published review package (defaults to public only)
lab --root ./my-study export --out ./review-pack --mode formal --visibility public

# 8. Start the HTTP MCP server (enforces Bearer token auth by default; run `lab auth init` first)
research-ledger-mcp --root ./my-study --transport http --host 127.0.0.1 --port 8765
```

MCP also exposes `get_plan` / `draft_plan`; CLI includes `lab draft-plan`, `lab record-batch`, `lab record-claim`, `lab call`, and `lab bind`.

</details>

---

## 0.8.0 · Paged reads and batch readback

- **Lighter default installs**: New Codex and Antigravity installs default to `--mode core`, keeping Field Notes and Research Review opt-in.
- **Progress views** — Use `brief` for repeated runs, `get_current_status(view="window")` for the latest ten and `attention_only=true` for alerts. Use the default `full` or `compact` for all IDs.
- **Evidence and reconciliation** — Page through IDs and hashes with `list_evidence(view="summary")`. Ingest and check a named local public batch with `lab reconcile --readback BATCH_ID`. See [usage and limits](docs/READBACK.md).
- **Runtime consistency checks (`lab lint`)**: Optionally capture resolved runtime parameters and environment at the point of use, then compare plan vs. manifest vs. observation offline (see [Runtime Audit (ZH)](docs/RUNTIME_AUDIT_ZH.md)).
- **Clearer engineering progress (`06`)**: `personal-dev` separates finished runs, artifact verification counts, and pending approvals.

![Three views of four equivalent runs and one interruption](docs/images/progress-views-en.svg)

*The illustration omits fingerprints and other fields. See the [Bilingual Glossary](docs/GLOSSARY.md) for complete definitions.*

### Offline benchmarks

| Metric | Benchmark result |
|---|---:|
| Chinese research rules and main skill (v0.6.1 → v0.8.0) | 2,581 → 1,145 tokens (55.64% fewer) |
| Total handoff volume across nine scripted scenarios (v0.7.0 legacy → v0.8.0 optimized) | 219,900 → 130,895 tokens (40.48% fewer) |
| CLI calls across the same scenarios | 135 → 119 (11.85% fewer) |
| Matching selected fields and target evidence hashes | 9/9 scenarios |

The script selects a read strategy for each scenario. Upgrading while keeping the old commands reduced total tokens by 1.51%. These offline counts cannot predict API bills or research quality. Everyday use requires no benchmark tools. See the [full report and repeat measurements](docs/BENCHMARKS.md).

---

## Core Interactive Panels & Optional Extensions

> **Note on extensions**: `--mode full` Codex and Antigravity installs include both **Research Review** and **Field Notes** out of the box. Default `--mode core` or standalone `research-ledger-mcp` setups can enable them on demand. Panel screenshots use synthetic data.

### 1. Research Review Workbench (Strictly Read-Only)

> Independent read-only extension: **does not require Field Notes, never reads `notes/`, never modifies `ledger.sqlite` or `00~08`, and never exposes approval or mutation endpoints**.

Explore tasks and verification groups on the timeline, or open Handoff to spot exceptions. This example includes an interruption; artifact checks are counted separately from approval requests:

![Research Review showing runs, artifact checks and interruptions by task](docs/images/review-tasks-en.png)

**How to enable**: Pass `--with-review` alongside core or run `--mode review-only`; open the local browser window via `lab --root ./my-study review-ui --open` (binds strictly to `127.0.0.1`, auto-exits when idle); or install the standalone Antigravity plugin [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review). See [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md).

### 2. Proposal Review & Human Approval Isolation

![A pending pilot proposal in the read-only agent panel](docs/images/workflow-preview-en.png)

The screenshot above shows the **read-only Proposal Review panel inside an agent session**. To prevent autonomous self-approval, default `stdio` and `agent`-token HTTP sessions hide and reject (`403 Forbidden`) all approval tools; the side-pane card is strictly for inspecting pending proposals and diffs. Human decisions happen through a dedicated human channel:

- **Local Desktop Review & History Grouping Window (Recommended)**: Run `lab --root ./my-study review --gui` (zero-port, no-browser-bridge desktop window) to approve proposals or confirm/undo history groups, then refresh the panel.
- **Interactive Terminal Panel**: Run `lab --root ./my-study review` (local or `--remote <url>`).
- **Dedicated `human_approver` HTTP Channel / Git PR**: Action buttons unlock inside the MCP Apps panel only when connected with a separate `human_approver` Bearer token.

Approved changes automatically propagate to `08` Current Progress and the `07` decision index; if a proposal changes before confirmation, `PROPOSAL_STALE` blocks approval and shows the exact diff.

### 3. Optional Extension: Field Notes (On-Demand)

> **Opt-in by design**: Enable **Field Notes** only when you need an informal sidecar for fleeting multi-AI excerpts.

![Field Notes buckets with one unclassified note](docs/images/field-notes-preview-en.png)

- **Verbatim Capture & Zero AI Summary Pollution**: Paste just the excerpt to save (unselected bucket saves to **Unclassified**) into `notes/<bucket>/`, pinned to `ledger_seq` & Git branch, while mechanically rejecting AI summary fields and locking content with `immutable_sha256`.
- **On-Demand Context Loading**: `note_open` shows bucket counts first and only loads note bodies when you open a bucket or search; supports bilingual card browsing, inline edit, and safe delete (non-empty buckets migrate notes to `Archive`).
- **Strict Physical Isolation**: Never leaks into `08`, `TIMELINE.md`, or `lab export --mode formal`, and returns `403` for `blind_reviewer`.

**How to enable**: Select in `lab --root ./my-study setup`, pass `--with-notes` / `--mode notes-only`, run `lab --root ./my-study note ui --open`, or install [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes). See [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md).

---

## Integration Modes & Supported Clients

This repository ships **Local `Skill` + Git Workflow** (`SKILL.md` + `AGENTS.md` + `lab` CLI + Git hooks) and **Cross-Client `MCP` Server** (`research-ledger-mcp`, `stdio` & Streamable HTTP), powered by the same zero-dependency Python engine.

> **Unified Approval Rule**: Autonomous AI agent sessions can never self-approve (`403 Forbidden` enforced server-side). MCP Apps panels render proposal cards in read-only mode during agent sessions; human approvals happen via `lab review --gui`, terminal `lab review`, a dedicated `human_approver` HTTP channel, or Git PR. Local loopback windows (`lab note ui` / `lab review-ui`) do not include approval controls.

| Client | Transport | Setup Command / Plugin | Panel View & Human Approval Surface |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab install antigravity` (custom: `lab setup-client antigravity ...`, or modular plugins: [Core](plugins/antigravity/research-ledger) / [Field Notes](plugins/antigravity/research-ledger-field-notes) / [Research Review](plugins/antigravity/research-ledger-review)) | MCP Apps side-pane (read-only in agent sessions; approval unlocked only on `human_approver` HTTP channel) + `lab review --gui` / `lab review` |
| **OpenAI Codex (Local Plugin / CLI)** | `stdio` / Streamable HTTP | `lab install codex` (offline / custom: [Local plugin](plugins/codex/README.md) `plugins/codex/build_local.py` or `lab setup-client codex`) | Plugin renders read-only MCP Apps proposal cards; server-side `403` + `lab review --gui` / `lab review` / Git PR |
| **WorkBuddy / CodeBuddy** | `stdio` / Streamable HTTP | `lab bundle workbuddy --out ./workbuddy-bundle --lang en` (CodeBuddy Web UI: `lab setup-client codebuddy --mode full --with-review`) | MCP Apps / local browser window + `lab review --gui` / `lab review` |
| **TraeWork / TRAE IDE** | `stdio` / Streamable HTTP | `lab bundle traework --out ./traework-bundle --lang en` (TRAE IDE: `lab setup-client trae`) | Local browser window / MCP + `lab review --gui` / `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness` (`cordis.patch.yml`) | `lab review --gui` / `lab review` / Git PR |
| **Claude Code / Cursor / Any MCP** | `stdio` / Streamable HTTP | `mcpServers` JSON above or `lab setup-client claude-code` / `cursor` / `generic` | `lab review --gui` / `lab review` / Git PR |

See full configuration details, credential variables, and the multi-project session isolation matrix in [docs/CLIENT_SETUP.md](docs/CLIENT_SETUP.md).

---

## Document Skeleton & Profile Mapping

### 1. Research Profile (`academic-research`, default — `--lang en` or `--lang zh`)

Every workspace combines unnumbered entrypoints, the fixed `00~08` core research documents, optional project-specific appendices, and read-only evidence:

| File / Directory | Purpose | Write Rule |
| --- | --- | --- |
| `AGENTS.md` | Multi-agent operating rules, guardrails, and handoff checklist | Fixed Spec |
| `README.md` | Navigation index, verified relative links, and registered evidence overview | Generated (Read-Only) |
| `TIMELINE.md` | Chronological milestone and evolution timeline across all phases | Generated (Read-Only) |
| `00-research-plan.md` | Initial project roadmap, milestones, and approved scope revisions | Append-Only *(active pointer gated)* |
| `01-core-objectives.md` | Core research questions, hypotheses, and explanation boundaries | Append-Only *(active pointer gated)* |
| `02-related-literature.md` | Literature notes, method comparisons, and citation traceability | Working (Writable) |
| `03-datasets-and-preprocessing.md` | Frozen dataset manifests, inclusion/exclusion rules, SHA-256 versions & isolation | Append-Only *(version switch gated)* |
| `04-planned-experiments.md` | Draft ideas (`working_writable`) + frozen specs with pre-registered thresholds (`append_only` forks) | Sectioned *(freeze gated)* |
| `05-completed-experiments.md` | Objective run ledger separating Batch (`execution`/`verification`) from Claim citability | Append-Only |
| `06-failures-and-negative-findings.md` | Tech failures, neutral below-threshold review items, validity downgrades & abandoned routes | Append-Only *(linked to `05`)* |
| `07-key-decisions.md` | Auto-generated status index at top + append-only decision body below | Hybrid *(Index Read-Only + Body Append-Only)* |
| `08-current-progress.md` | **Single active entry point**: `ledger_seq`, active versions, scoped conflicts, citable & held claims | Generated (Read-Only) |
| `appendices/` | Optional project-specific documents (method naming tables, protocols, independent audits) | Optional |
| `evidence/` | Immutable raw artifacts (`runs/`, `datasets/`, `audits/`) referenced via `ev://` or relative paths | Read-Only Archive |

### 2. Personal Software Profile (`personal-dev`) & Engineering Validation Records

Switch with `--profile personal-dev --lang en` for a lightweight engineering skeleton on the exact same engine:

`00-vision-and-scope.md` · `01-architecture-and-stack.md` · `02-planned-iterations.md` · `03-completed-iterations.md` · `04-known-issues-and-pitfalls.md` · `05-architecture-decisions-adr.md` · `06-current-progress.md` *(auto-generated)*.

- **Engineering validation records**: Use `record_batch` or `lab reconcile` for each run (including failures and interruptions) with summaries and evidence. Use `record_claim` for key findings that need standalone tracking.
- **Validation scope tagging**: Batch `summary` accepts optional `validation_scope` tags (`automated`, `simulated`, `real_client`, `real_device`, `production`, `manual`) and `validation_note` for coverage and limitations. Both are excluded from parameter comparisons and grant no approval (missing fields display as `Unspecified`). After upgrading, run `lab render` against the verified project to refresh `06`.

Excerpt from the generated `06` progress document with sample data: eight of nine runs finished, all nine still need artifact verification, and no proposals await review.

![Engineering progress excerpt](docs/images/engineering-en.png)

---

## Architecture & Core Design Guarantees

![Core ledger with optional notes, read-only review and runtime audit](docs/images/architecture-overview-en.svg)

| Capability | Guarantee |
| --- | --- |
| **Single Authority Ordering** | Supports `git_main_authority` (rebuilds strictly from `main` first-parent merge history, isolating unmerged branch/working-tree events and locking prior `ledger_seq`) and `mcp_server_authority` (central SQLite single-transaction ordering + offline `outbox` ACK). |
| **Mandatory Remote Auth & Verifiable Receipts** | Remote Streamable HTTP enforces Bearer tokens (`401` on missing/invalid credentials). Approvals are HMAC-SHA256 signed with a gitignored server key binding `content_sha256` + `grant_scope` (`403` on tampered receipts), preserving zero double-approval and TOCTOU `PROPOSAL_STALE` diffs. |
| **Batch vs. Claim 5-Tuple Lineage** | `Batch` tracks engineering state; `Claim` tracks 6-state citability (`unapproved`, `citable`, `citable_restricted`, `citation_hold`, `superseded`, `revoked`). Corrections cascade strictly along `derived_from` edges. |
| **Neutral Threshold Checks** | Results below a pre-registered threshold emit a neutral `below_threshold_pending_review` fact — never auto-labeling a method as invalid. |
| **Scoped & Visibility-Filtered Atomic Export** | Conflicting submissions attach to `scope_key` in `08` without blocking unrelated modules. `lab export` packages strictly by scope and visibility (default: `public`), validates SHA-256 and `ev://` links in staging, and publishes atomically. |
| **Immutable Evidence & Cross-Machine >20 MB Push** | Every `ev://<id>` binds permanently to an immutable SHA-256 version (`--new-version` mints `@vN`). `lab reconcile --remote` auto-uploads `<= 20 MB` artifacts; `lab evidence push` streams `> 20 MB` files over HTTP, with secret scanning, role isolation, and 32 KB slice limits. |
| **Zero Extra LLM Calls** | Ingestion, hashing, threshold checks, reconciliation, view rendering, and review-pack export are 100% deterministic scripts. |

---

## Release Notes, Acceptance Suite & License

- **Release notes**: [0.8.0 Paged reads and batch readback](https://github.com/W1413580489/research-ledger/releases/tag/v0.8.0) · [All releases](https://github.com/W1413580489/research-ledger/releases)
- **Automated acceptance suite**:
  ```bash
  pip install -e ".[dev]"
  python -m pytest -v
  ```
- **License**: [MIT](LICENSE) from version 0.6.0 onward.
