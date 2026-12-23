<div align="center">

# Research Ledger

**Shared Memory & Experiment Ledger for Multi-Agent Research & Dev (Skill + MCP)**

Keep every AI agent and client in sync on one verifiable ledger — no more manual copy-pasting across chats.

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

**Core Guides**: [中文文档](README_ZH.md) · [5-Min Tutorial](docs/TUTORIAL.md) · [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Migration Guide](docs/MIGRATION.md) · [Bilingual Glossary](docs/GLOSSARY.md)

**Extensions & Plugins**: [Field Notes](docs/FIELD_NOTES.md) · [Research Review](docs/RESEARCH_REVIEW.md) · [Codex Local Plugin](plugins/codex/README.md) · [Agent Workflow](src/research_ledger/data/templates/references/workflow.md)

</div>

**For everyday use, download the [latest stable release](https://github.com/W1413580489/research-ledger/releases/latest).** The current stable version is 0.4.2. The 0.5.0.dev0 features described below are available for testing on main.

---

## Why Use Research Ledger?

During empirical research or complex software engineering, you rarely finish everything inside one chat window. **One agent runs experiments, another audits results, a third drafts the paper, and another implements the next iteration** — often across different tools. Without a shared verifiable ledger, you end up manually forwarding context between sessions while risking overwritten history, contradictory metrics, repeated dead ends, and broken local links.

**Research Ledger turns multi-agent chaos into a verifiable, self-maintaining memory layer:**

- **Paper Drafting Support**: Every citable number is indexed by `(pool, comparison, metric, evidence_version, batch)` with explicit citability states (`Citable`, `Citable (Restricted)`, `Citation Hold`, `Unapproved`), so writing agents always cite verified numbers with their exact boundaries.

- **End-to-End Research Retrospective**: Automatically preserves your milestone timeline, structured negative findings, post-hoc validity downgrades, and abandoned routes — preventing new agents from repeating past mistakes.

- **Next-Round Experiment Design & Zero-Retelling Handoffs**: Any newly joined agent reads a single auto-generated entry page (`08-current-progress.md`) to immediately see the active objective, frozen baselines, isolated conflicts, and next planned runs.

- **Works for Personal Software Projects Too**: Pass `--profile personal-dev` to switch the same engine into a lightweight project memory assistant (vision, architecture, ADRs, completed iterations, known pitfalls, and live progress).

### End-to-End Flow: Run Experiment → Auto-Ingest → Next Agent Handoff

![From experiment design to a human citation decision](docs/images/lifecycle-flow-en.svg)

---

## Two Drop-In Integration Modes (Skill + MCP)

This repository ships **two drop-in integration modes** powered by the exact same zero-dependency Python engine:

- **Local `Skill` + Git Workflow (`SKILL.md` + `AGENTS.md` + `lab` CLI + Git hooks)**: for multi-agent setups sharing a local workspace or Git repository.

- **Cross-Client `MCP` Server (`research-ledger-mcp`, `stdio` & Streamable HTTP)**: for collaborating across different AI clients (**Antigravity**, **Codex Local Plugin / CLI**, **TRAE IDE / TraeWork**, **WorkBuddy**, **CodeBuddy Code Web UI**, **DeepSeek Harness**, **Claude Code**, **Cursor**) or across separate machines without a shared folder.

### 0.4.1 Engineering validation records

For personal-dev, reserve save_discussion for plans and consensus. Record each actual test, regression or device run through record_batch or a manifest with lab reconcile, then record_claim for observed outcomes, including failures. Preserve interruption evidence without inventing metrics.

Batch summary accepts optional validation_scope tags (automated, simulated, real_client, real_device, production, manual) and validation_note for coverage and limitations. They are excluded from parameter comparisons and grant no approval. Missing fields display as Unspecified. After upgrading, run lab render against the verified project to refresh 06 and append history to 03. Update installed client Skills separately.

### 0.5.0 preview · Timeline groups, handoffs and upgrade checks

Start a new session with a [task handoff](docs/RESEARCH_REVIEW.md#task-handoff) to check progress, exceptions and evidence links.

**Try the preview** in a separate Python 3.11+ virtual environment with a copy of your archive. These commands install the server and CLI. Point your MCP client to the new environment and restart it.

```sh
python -m pip install "https://github.com/W1413580489/research-ledger/archive/8e978473810af62c8222de0b9a0ddf9c21f8022d.zip"
lab version
```

The review tool can group explicitly tagged runs on request. Switch between Tasks, Groups and All events. Untagged records stay visible individually. [Tag new runs](docs/RESEARCH_REVIEW.md#grouped-timeline-index) with optional `summary.timeline_group` when supported. [Panel screenshot with synthetic data](docs/images/review-050-tasks-en.png). Existing events and evidence stay intact. Update local skill copies separately when upgrading the server. [Query and upgrade notes](docs/RESEARCH_REVIEW.md#grouped-timeline-index) Before recording, [look up and reuse groups](docs/GROUPS.md) by plan. The server assigns new IDs.

Use [History preview](docs/RESEARCH_REVIEW.md#history-preview) for older runs. Linking and undo require local confirmation.

Development builds support `lab version` and offline `lab doctor`. Only `lab update --check` queries GitHub. [Upgrade and rollback](docs/CLIENT_SETUP.md#offline-diagnostics)

Open [Handoff](docs/RESEARCH_REVIEW.md#task-handoff) on the timeline for task dates, outstanding issues and evidence. Text clients can request `review_timeline({"handoff":true})` separately.

### 0.4.2 Create your first archive in chat

With the multi-project server and Research Ledger skill enabled, open the project folder and ask:

> Create a research archive for this project called “Strawberry lesion study.”

The assistant asks only for missing details. Use the host’s question cards if available, or reply in text: “Create a research-archive subfolder and bind this workspace.” If you already have an archive, ask to resume it instead.

In an MCP Apps host, you can also open a plugin panel and use the Research Archive Identity Card. With both paths set to the same folder as shown, the English panel creates a `research-archive` subfolder for research or `project-archive` for engineering.

<p align="center"><img src="docs/images/archive-setup-en.png" width="520" alt="First-time archive setup with the research template and workspace binding selected"></p>

*Screenshot of the plugin running in Edge with a simulated host and sample data. Native question cards vary by client and mode.*

- **Workspace binding (default)** writes `.research-ledger.json` after confirmation. Reopen the original workspace in a new chat and verify the project name and UUID.
- **Current session only** requires a reliable session ID. It leaves workspace associations unchanged. Files you create remain on disk.

[First-time setup and resume](docs/TUTORIAL.md) · [Client compatibility](docs/CLIENT_SETUP.md#desktop-client-compatibility)

---

## Architecture Overview

![Codex, Antigravity and the CLI connect to a shared archive](docs/images/architecture-overview-en.svg)

---

## Proposal Review & Human Approval Model

### 1. Pending Proposal Review Card & Auto-Generated `08` Current Progress

![A pending pilot proposal in the read-only agent panel](docs/images/workflow-preview-en.png)

### 2. Read-Only Agent View vs. Human Approval Channels

The screenshot above shows the **read-only Proposal Review panel inside an agent session**. To prevent autonomous self-approval, default `stdio` and `agent`-token HTTP sessions hide and reject (`403 Forbidden`) all approval tools; the side-pane card is strictly for inspecting pending proposals and diffs.

Human decisions (approve, edit JSON & approve, defer, dismiss) happen through a dedicated human channel:

- **Local Desktop Review Window (Recommended)**: Run `lab --root ./my-study review --gui` on the machine hosting the ledger (a zero-port, no-browser-bridge desktop window), then click refresh in the panel.

- **Interactive Terminal Panel**: Run `lab --root ./my-study review` (supports local ledgers, or pass `--remote <url>` for remote HTTP servers).

- **Dedicated `human_approver` HTTP Channel / Git PR**: Only when an MCP Apps client connects with a separate `human_approver` Bearer token do action buttons unlock inside the panel; Git workflows may also review via PR.

Approved changes automatically propagate to `08` Current Progress and the `07` decision index. If a proposal changes before confirmation, `PROPOSAL_STALE` blocks approval and prompts a diff check; any unauthorized approval returns `403`.

---

> **Note on the two optional extensions below**: The Codex local plugin and full Antigravity bundle include both Field Notes and Research Review out of the box. The opt-in instructions below apply to standalone `research-ledger-mcp` setups or modular plugin installs. Panel screenshots use synthetic data.

## Optional Extension 1: Field Notes (On-Demand)

> **Opt-in by design**: By default, `research-ledger-mcp` runs in **`--mode core`** (main Research Ledger only, zero extra tools or panels). Enable **Field Notes** only when you need an informal sidecar for fleeting multi-AI insights.

![Field Notes buckets with one unclassified note](docs/images/field-notes-preview-en.png)

- **Save just the excerpt**: Leaving the bucket unselected saves to **Unclassified**. Opening the panel with `note_open` and browsing bucket counts never retrieves past note bodies — choose a bucket or search to load notes.

- **Zero AI Summary Pollution**: Captures only your verbatim excerpt and short intent into customizable physical buckets (`notes/<bucket>/`), automatically pinned to `ledger_seq` & Git branch, while mechanically rejecting AI summary/analysis fields and locking Sections 1–2 with `immutable_sha256`.

- **Card-Based Bilingual UI (`--lang en` / `--lang zh`)**: Clean two-column quick capture (auto-resets after save), clickable bucket cards with inline edit / safe delete (non-empty buckets prompt before migrating notes to `Archive`), and plain-text note cards stripped of Markdown noise.

- **Strict Isolation**: Never leaks into `08`, `TIMELINE.md`, or `lab export --mode formal`, and returns `403` for `blind_reviewer`.

### How to Enable On Demand

1. **Interactive Setup Wizard**: Run `lab --root ./my-study setup` to choose language (`en`/`zh`), client, and whether to enable Field Notes.

2. **CLI / MCP Flags**: Pass `--with-notes` (or `--mode full`) alongside the core ledger, `--mode notes-only` to use Field Notes standalone without `00~08`, or run `lab --root ./my-study note ui --open` for the local loopback browser window.

3. **Independent Antigravity Plugin**: Install [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes) alongside [plugins/antigravity/research-ledger](plugins/antigravity/research-ledger). See [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md).

---

## Optional Extension 2: Research Review (Strictly Read-Only)

> **Independent Read-Only Extension**: Research Review installs independently on top of Research Ledger Core **without requiring Field Notes, never reads `notes/`, never modifies `ledger.sqlite` or `00~08`, and never exposes approval or mutation endpoints**.

Opening the panel enters one of three direct views:

- **Research Roadmap (`#roadmap`) & Experiments Panorama (`#experiments`)**: Approved plans and their explicit descendants appear on the roadmap. Independent drafts remain under **Unlinked**, with their runs visible in **Experiments**. Both runs below finished, but the artifacts await verification and the claims remain unapproved.

![The experiments table shows two finished runs pending verification, with unapproved claims](docs/images/experiments-en.png)

- **Research Timeline Replay (`#timeline`)** offers task, group and event views. In this synthetic 0.5.0 preview, Practice design spans three groups and nine runs. Two await verification and one had an exception or interruption.

![Task overview and verification groups](docs/images/review-050-tasks-en.png)

[Groups](docs/images/review-050-groups-en.png) · [All events](docs/images/review-050-replay-en.png) · [Handoff](docs/images/review-050-handoff-en.png)

### How to Enable On Demand

1. **MCP Server Flags**: Append `--with-review` alongside core, or run `--mode review-only` as a standalone read-only server.

2. **Local Browser Window**: Run `lab --root ./my-study review-ui --open` (binds strictly to `127.0.0.1`, auto-exits when idle; `--create-launcher` creates a no-terminal shortcut).

3. **Independent Antigravity Plugin**: Install [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review). See [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md).

---

## Document Skeleton (`00~08` & Profile Mapping)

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
| `07-key-decisions.md` | Auto-generated status index at top + append-only decision body below (zero double-approval) | Hybrid *(Index Read-Only + Body Append-Only)* |
| `08-current-progress.md` | **Single active entry point**: `ledger_seq`, active versions, scoped conflicts, citable & held claims | Generated (Read-Only) |
| `appendices/` | Optional project-specific documents (method naming tables, protocols, independent audits) | Optional |
| `evidence/` | Immutable raw artifacts (`runs/`, `datasets/`, `audits/`) referenced via `ev://` or relative paths | Read-Only Archive |

### 2. Personal Software Profile (`personal-dev`)

Switch with `--profile personal-dev --lang en` for a lightweight engineering skeleton on the exact same engine:

`00-vision-and-scope.md` · `01-architecture-and-stack.md` · `02-planned-iterations.md` · `03-completed-iterations.md` · `04-known-issues-and-pitfalls.md` · `05-architecture-decisions-adr.md` · `06-current-progress.md` *(auto-generated)*.

---

## Core Design Guarantees

| Capability | Guarantee |
| --- | --- |
| **Single Authority Ordering** | Choose `git_main_authority` (branches commit immutable `.research-lab/events/*.json`; `lab rebuild` reads strictly from `main` first-parent merge history via `git log`/`git show`, isolating unmerged branch/working-tree events and locking prior `ledger_seq`) or `mcp_server_authority` (central SQLite single-transaction ordering + offline `outbox` ACK sync). |
| **Mandatory Remote Auth & Verifiable Receipts** | Remote Streamable HTTP requires valid Bearer tokens by default (`401` on missing/invalid credentials; sessions bound to authenticated roles). Approvals are HMAC-SHA256 signed with a gitignored server secret (`.research-lab/approval_secret.key`) and bind `content_sha256` + `grant_scope`; receipt reuse accepts only server-issued or independently HMAC-verified receipts (`403` on forged/tampered receipts), while preserving zero double-approval and TOCTOU `PROPOSAL_STALE` diffs. |
| **Batch vs. Claim 5-Tuple Lineage** | `Batch` holds engineering state; `Claim` holds citability (`unapproved`, `citable`, `citable_restricted`, `citation_hold`, `superseded`, `revoked`). Corrections cascade strictly along `derived_from` edges without affecting unrelated metrics. |
| **Neutral Threshold Checks** | Results below a pre-registered threshold emit a neutral `below_threshold_pending_review` fact (`uninvestigated`) — never auto-labeling a method as invalid. |
| **Scoped & Visibility-Filtered Atomic Export** | Conflicting submissions attach to a `scope_key`, stay transparently visible in `08`, and never block unrelated modules. `lab export` packages strictly by scope and allowed visibilities (default: `public` only), pulls & SHA-256 verifies referenced hosted `ev://` artifacts from content-addressed storage, validates every link in a staging directory, and atomically publishes only after all checks pass (preserving prior output on failure). |
| **Immutable Evidence Versioning & Cross-Machine 20 MB Tiering** | Every `ev://<id>` is permanently pinned to an immutable SHA-256 content version (same version can promote `local_only` -> `hosted_available`; content changes mint `@v2`/`@vN` via `--new-version` while preserving old refs, and `ev://<id>@sha256:<prefix>` is supported). `lab reconcile --remote <url>` auto-uploads `<= 20 MB` artifacts over HTTP and registers `> 20 MB` raw files as `local_only` with summaries; `lab evidence push --remote <url>` streams `> 20 MB` files via HTTP `PUT /evidence/<id>/upload` (`Expect: 100-continue`). Enforces logical `ev://` IDs only, streaming secret scanning, role visibility isolation (`public` / `holdout_isolated` / `blind_restricted`), 32 KB slice cap & binary summary-only guard, and untrusted data envelopes. |
| **Zero Extra LLM Calls** | Batch ingestion, hashing, threshold checks, reconciliation, view rendering (`08`, `README.md`, `TIMELINE.md`, `07` index), and review-pack export are 100% deterministic scripts. |

---

## Supported Clients

> **Unified Approval Rule**: Autonomous AI agent sessions can never self-approve (`403 Forbidden` enforced server-side). Clients with MCP Apps panels render proposal cards in **read-only mode** during agent sessions. Human approvals happen via the local desktop window `lab review --gui`, terminal `lab review` (local or `--remote`), a separate `human_approver` HTTP channel, or Git PR. Local loopback browser windows (`lab note ui` / `lab review-ui`) serve Field Notes and Research Review only and **do not include approval controls**.

| Client | Transport | Setup Command / Plugin | Panel View & Human Approval Surface |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup-client antigravity --multi-project --mode full --with-review --out-dir ...` (Modular plugins: [Core](plugins/antigravity/research-ledger) / [Field Notes](plugins/antigravity/research-ledger-field-notes) / [Research Review](plugins/antigravity/research-ledger-review)) | MCP Apps side-pane (read-only in agent sessions; approval unlocked only on dedicated `human_approver` HTTP channel) + Desktop `lab review --gui` / Terminal `lab review` |
| **OpenAI Codex (Local Plugin / CLI)** | `stdio` / Streamable HTTP | [Local plugin](plugins/codex/README.md) (`plugins/codex/build_local.py`) or `lab setup-client codex` (`config.toml` + `AGENTS.md`) | Plugin renders read-only MCP Apps proposal cards; server-side `403` + Desktop `lab review --gui` / Terminal `lab review` / Git PR |
| **CodeBuddy Code Web UI** | `stdio` / Streamable HTTP | `lab setup-client codebuddy --mode full --with-review` | MCP Apps panel (read-only in agent sessions) + Desktop `lab review --gui` / Terminal `lab review` |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae` (`.trae/mcp.json`) | Desktop `lab review --gui` / Terminal `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness` (`cordis.patch.yml`) | Desktop `lab review --gui` / Terminal `lab review` / Git PR |
| **Claude Code / Cursor / Any MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | Desktop `lab review --gui` / Terminal `lab review` / Git PR |

See full configuration details, credential variables, and the multi-project session isolation matrix in [docs/CLIENT_SETUP.md](docs/CLIENT_SETUP.md).

---

## Quick Start

> New to Research Ledger? Follow the [5-Minute Tutorial](docs/TUTORIAL.md) for a step-by-step walkthrough of both the core ledger and the optional Field Notes extension.

### 1. Install & Run the 30-Second Demo

```bash
# Install (Python 3.11+, zero runtime dependencies)
pip install -e .

# Run the 30-second self-contained demo (both academic-research & personal-dev)
python examples/run_demo.py
```

### 2. Plugin setup and first archive

After installing the Python package above, set up your client plugin:

- **Codex users**: Follow the [Codex local plugin instructions](plugins/codex/README.md) to build and install via `plugins/codex/build_local.py` (`--multi-project` enabled by default).

- **Antigravity users**: Build the full all-in-one bundle (back up any existing configuration first):

  ```bash
  lab setup-client antigravity --multi-project --mode full --with-review --lang en \
    --out-dir ~/.gemini/config/plugins/research-ledger
  ```

Both plugins share three skills and five reference guides. MCP adds `get_plan` (inspect a plan) and `draft_plan` (create or update a draft); CLI adds `lab draft-plan`, `lab record-batch`, `lab record-claim`, `lab call`, and `lab bind` for multi-project management. See [Parameters](src/research_ledger/data/templates/references/tools.md) · [Examples](src/research_ledger/data/templates/references/examples.md).

### 3. Initialize Your Project & Daily Commands

> Use a **new empty folder** to avoid overwriting existing `README.md` and `AGENTS.md` files. For an existing archive, skip initialization and verify its identity with `lab --root ./my-study status`; for existing repositories, see the [Migration Guide](docs/MIGRATION.md).

Initialize your own project (pass `--lang en` for English documents or `--lang zh` for Chinese):

```bash
# 1. Initialize a project (use --profile personal-dev for software projects)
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
# Or report from Laptop A to a central HTTP MCP server & push >20MB raw artifacts on demand:
# lab --root ./my-study reconcile --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"
# lab --root ./my-study evidence push <evidence_id> <raw_file> --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"

# 6. Export a scoped, visibility-filtered, atomically published review package (defaults to public only)
lab --root ./my-study export --out ./review-pack --mode formal --visibility public

# 7. Start the MCP server (HTTP enforces Bearer token auth by default; run `lab auth init` first)
research-ledger-mcp --root ./my-study --transport http --host 127.0.0.1 --port 8765
```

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
