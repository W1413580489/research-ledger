<div align="center">

# Research Ledger

**Shared Memory & Experiment Ledger for Multi-Agent Research & Dev (Skill + MCP)**

Keep every AI agent and client in sync on one verifiable ledger — no more manual copy-pasting across chats.

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

**Core Guides**: [中文文档](README_ZH.md) · [5-Min Tutorial](docs/TUTORIAL.md) · [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Migration Guide](docs/MIGRATION.md) · [Bilingual Glossary](docs/GLOSSARY.md)

**Extensions & Plugins**: [Research Review](docs/RESEARCH_REVIEW.md) · [Field Notes](docs/FIELD_NOTES.md) · [Groups & Reuse](docs/GROUPS.md) · [Codex Local Plugin](plugins/codex/README.md) · [Agent Workflow](src/research_ledger/data/templates/references/workflow.md)

</div>

**[Stable release 0.5.1](https://github.com/W1413580489/research-ledger/releases/tag/v0.5.1)** improves review & history-preview readability, adds interactive `lab history-link`, and lets you confirm or undo history groups directly in the local desktop window (`lab review --gui`). Upgrade in place and keep your archive.

---

## Why Use Research Ledger?

During empirical research or complex software engineering, you rarely finish everything inside one chat window. **One agent runs experiments, another audits results, a third drafts the paper, and another implements the next iteration** — often across different tools. Without a shared verifiable ledger, you end up manually forwarding context between sessions while risking overwritten history, contradictory metrics, repeated dead ends, and broken local links.

**Research Ledger turns multi-agent chaos into a verifiable, self-maintaining memory layer:**

- **Paper Drafting Support**: Every citable number is indexed by `(pool, comparison, metric, evidence_version, batch)` with explicit citability states (`Citable`, `Citable (Restricted)`, `Citation Hold`, `Unapproved`), so writing agents always cite verified numbers with exact boundaries.
- **End-to-End Research Retrospective**: Automatically preserves your milestone timeline, structured negative findings, post-hoc validity downgrades, and abandoned routes — preventing new agents from repeating past mistakes.
- **Next-Round Experiment Design & Zero-Retelling Handoffs**: Any newly joined agent reads a single auto-generated entry page (`08-current-progress.md`, or the `0.5.0` task handoff summary) to immediately see the active objective, frozen baselines, isolated conflicts, and next planned runs.
- **Works for Personal Software Projects Too**: Pass `--profile personal-dev` to switch the same engine into a lightweight project memory assistant (vision, architecture, ADRs, completed iterations, known pitfalls, and live progress).

### End-to-End Flow: Run Experiment → Auto-Ingest → Next Agent Handoff

![From experiment design to a human citation decision](docs/images/lifecycle-flow-en.svg)

---

## Quick Start

> New to Research Ledger? Follow the [5-Minute Tutorial](docs/TUTORIAL.md) for a step-by-step walkthrough of both the core ledger and optional extensions.

### 1. Install / Upgrade to 0.5.1 & 30-Second Demo

> **Upgrading**: Back up your archive and client settings first. Install the wheel in the Python 3.11+ environment running MCP, refresh local Skill copies, and restart your client. For editable installs, check out `v0.5.1` and reinstall from source.

```bash
# Option A: Install or upgrade stable release 0.5.1 (Python 3.11+, zero runtime dependencies)
python -m pip install --upgrade "https://github.com/W1413580489/research-ledger/releases/download/v0.5.1/research_ledger-0.5.1-py3-none-any.whl"
lab version

# Option B: Editable install from source & run the 30-second self-contained demo
pip install -e .
python examples/run_demo.py
```

- Run `lab version` to inspect actual loaded versions and offline `lab doctor` to catch mismatches; only `lab update --check` queries GitHub ([upgrade & rollback notes](docs/CLIENT_SETUP.md#offline-diagnostics)).

### 2. Set Up a Client Plugin & Create Your First Archive

After installing the Python package above, install your client plugin (both plugins share three skills and five reference guides, with `--multi-project` enabled by default):

- **Codex users**: Follow the [Codex local plugin instructions](plugins/codex/README.md) to build and install via `plugins/codex/build_local.py`.
- **Antigravity users**: Build the full all-in-one bundle (back up any existing configuration first):

  ```bash
  lab setup-client antigravity --multi-project --mode full --with-review --lang en \
    --out-dir ~/.gemini/config/plugins/research-ledger
  ```

With the multi-project server and Research Ledger skill enabled, open your project folder and ask:

> Create a research archive for this project called “Strawberry lesion study.”

The assistant asks only for missing details. Use the host’s question cards if available, or reply in text: “Create a `research-archive` subfolder and bind this workspace.” If you already have an archive, ask to resume it instead.

In an MCP Apps host, you can also open a plugin panel and use the **Research Archive Identity Card** (when both paths point to the same folder as shown, the English panel creates a `research-archive` subfolder for research or `project-archive` for engineering):

<p align="center"><img src="docs/images/archive-setup-en.png" width="520" alt="First-time archive setup with the research template and workspace binding selected"></p>

*Screenshot of the plugin running in Edge with a simulated host and sample data. Native question cards vary by client and mode.*

- **Workspace binding (default)**: Writes `.research-ledger.json` after confirmation. Reopen the original workspace in a new chat to auto-resume and verify the project name and UUID.
- **Current session only**: Useful for temporary cross-project checks (requires a reliable session ID); leaves workspace associations unchanged while keeping created files on disk.
- **Handoffs & group reuse**: Start new sessions with [Task Handoff](docs/RESEARCH_REVIEW.md#task-handoff) (text clients can call `review_timeline({"handoff":true})`). Before recording new runs, [look up and reuse groups](docs/GROUPS.md) by plan (the server assigns new stable IDs). Use [History preview](docs/RESEARCH_REVIEW.md#history-preview) to review and locally confirm or undo links for older runs.

[First-time setup and resume](docs/TUTORIAL.md) · [Client compatibility](docs/CLIENT_SETUP.md#desktop-client-compatibility) · [Parameters](src/research_ledger/data/templates/references/tools.md) · [Examples](src/research_ledger/data/templates/references/examples.md)

### 3. CLI Initialization & Daily Commands

> Use a **new empty folder** to avoid overwriting existing `README.md` and `AGENTS.md` files. For an existing archive, verify its identity with `lab --root ./my-study status`; for existing repositories, see the [Migration Guide](docs/MIGRATION.md).

<details>
<summary>Expand full 7-step CLI workflow (init / auth / setup / review / reconcile / export / HTTP server)</summary>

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
# Or generate a client config directly with flags (defaults to --mode core):
# lab --root ./my-study setup-client codex --transport stdio --lang en --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang en --with-notes --with-review

# 4. Human approval: open the local desktop review window (recommended) or terminal TUI (local / --remote)
lab --root ./my-study review --gui
# lab --root ./my-study review

# 5. Reconcile manifests locally or over HTTP (auto-uploads <=20MB, registers >20MB local_only)
lab --root ./my-study reconcile
# Cross-machine reporting & >20MB raw artifact streaming push:
# lab --root ./my-study reconcile --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"
# lab --root ./my-study evidence push <evidence_id> <raw_file> --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"

# 6. Export a scoped, visibility-filtered, atomically published review package (defaults to public only)
lab --root ./my-study export --out ./review-pack --mode formal --visibility public

# 7. Start the MCP server (HTTP enforces Bearer token auth by default; run `lab auth init` first)
research-ledger-mcp --root ./my-study --transport http --host 127.0.0.1 --port 8765
```

MCP also exposes `get_plan` / `draft_plan`; CLI includes `lab draft-plan`, `lab record-batch`, `lab record-claim`, `lab call`, and `lab bind`.

</details>

---

## Core Interactive Panels & Optional Extensions

> **Note on extensions**: The Codex local plugin and full Antigravity bundle include both **Research Review** and **Field Notes** out of the box. The opt-in instructions below apply to standalone `research-ledger-mcp` setups or modular plugin installs. Panel screenshots use synthetic data.

### 1. Research Review Workbench (Strictly Read-Only)

> Independent read-only extension: **does not require Field Notes, never reads `notes/`, never modifies `ledger.sqlite` or `00~08`, and never exposes approval or mutation endpoints**.

#### Research Roadmap & Experiments Panorama (`#roadmap` / `#experiments`)

Approved plans and their explicit descendants appear on the roadmap; independent drafts remain under **Unlinked** while their runs stay visible in **Experiments**. In the table below, both runs finished, but their artifacts await verification and claims remain unapproved:

![The experiments table shows two finished runs pending verification, with unapproved claims](docs/images/experiments-en.png)

#### 0.5.0 Grouped Timeline & Task Handoff (`#timeline`)

Switch between **Tasks**, **Groups** and **All events**. Open **Handoff** for progress and exceptions. Untagged runs appear individually until you confirm a reversible history link. Original events and evidence stay intact.

| Tasks (Overview & Exception Counts) | Groups (Verification Group Runs) |
| --- | --- |
| ![Task overview and verification groups](docs/images/review-050-tasks-en.png) | ![Verification groups view](docs/images/review-050-groups-en.png) |
| **All Events (Point-in-Time Replay)** | **Handoff (Task Span, Risks & Evidence)** |
| ![All events timeline replay](docs/images/review-050-replay-en.png) | ![Task handoff summary view](docs/images/review-050-handoff-en.png) |

**How to enable**: Pass `--with-review` alongside core or run `--mode review-only`; open the local browser window via `lab --root ./my-study review-ui --open` (binds strictly to `127.0.0.1`, auto-exits when idle); or install the standalone Antigravity plugin [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review). See [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md).

### 2. Proposal Review & Human Approval Isolation

![A pending pilot proposal in the read-only agent panel](docs/images/workflow-preview-en.png)

The screenshot above shows the **read-only Proposal Review panel inside an agent session**. To prevent autonomous self-approval, default `stdio` and `agent`-token HTTP sessions hide and reject (`403 Forbidden`) all approval tools; the side-pane card is strictly for inspecting pending proposals and diffs. Human decisions happen through a dedicated human channel:

- **Local Desktop Review & History Grouping Window (Recommended)**: Run `lab --root ./my-study review --gui` (zero-port, no-browser-bridge desktop window) to approve proposals or select/confirm/undo history groups, then refresh the panel.
- **Interactive Terminal Panel**: Run `lab --root ./my-study review` (local or `--remote <url>`).
- **Dedicated `human_approver` HTTP Channel / Git PR**: Action buttons unlock inside the MCP Apps panel only when connected with a separate `human_approver` Bearer token.

Approved changes automatically propagate to `08` Current Progress and the `07` decision index; if a proposal changes before confirmation, `PROPOSAL_STALE` blocks approval and shows the exact diff.

### 3. Optional Extension: Field Notes (On-Demand)

> **Opt-in by design**: `research-ledger-mcp` runs in `--mode core` by default. Enable **Field Notes** only when you need an informal sidecar for fleeting multi-AI excerpts.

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
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup-client antigravity --multi-project --mode full --with-review --out-dir ...` (Modular plugins: [Core](plugins/antigravity/research-ledger) / [Field Notes](plugins/antigravity/research-ledger-field-notes) / [Research Review](plugins/antigravity/research-ledger-review)) | MCP Apps side-pane (read-only in agent sessions; approval unlocked only on `human_approver` HTTP channel) + `lab review --gui` / `lab review` |
| **OpenAI Codex (Local Plugin / CLI)** | `stdio` / Streamable HTTP | [Local plugin](plugins/codex/README.md) (`plugins/codex/build_local.py`) or `lab setup-client codex` | Plugin renders read-only MCP Apps proposal cards; server-side `403` + `lab review --gui` / `lab review` / Git PR |
| **CodeBuddy Code Web UI** | `stdio` / Streamable HTTP | `lab setup-client codebuddy --mode full --with-review` | MCP Apps panel (read-only in agent sessions) + `lab review --gui` / `lab review` |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae` (`.trae/mcp.json`) | `lab review --gui` / `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness` (`cordis.patch.yml`) | `lab review --gui` / `lab review` / Git PR |
| **Claude Code / Cursor / Any MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | `lab review --gui` / `lab review` / Git PR |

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

- **Engineering validation records (`0.4.1+`)**: Reserve `save_discussion` for plans and consensus; record each actual test, regression, or device run via `record_batch` (or manifest + `lab reconcile`) and record observed outcomes (including failures) via `record_claim`. Preserve interruption evidence without inventing metrics.
- **Validation scope tagging**: Batch `summary` accepts optional `validation_scope` tags (`automated`, `simulated`, `real_client`, `real_device`, `production`, `manual`) and `validation_note` for coverage and limitations. Both are excluded from parameter comparisons and grant no approval (missing fields display as `Unspecified`). After upgrading, run `lab render` against the verified project to refresh `06`.

---

## Architecture & Core Design Guarantees

![Codex, Antigravity and the CLI connect to a shared archive](docs/images/architecture-overview-en.svg)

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

## Run the Automated Acceptance Suite

```bash
pip install -e ".[dev]"
python -m pytest -v
```

---

## License

Licensed under **PolyForm Noncommercial License 1.0.0** ([LICENSE](LICENSE)):

- **Free** for personal, academic, research, educational, and noncommercial use.
- **Commercial use is not permitted** without a separate commercial license from the copyright holder.
