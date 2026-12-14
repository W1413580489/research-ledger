<div align="center">

# Research Ledger

**Shared Memory & Experiment Ledger for Multi-Agent Research & Dev (Skill + MCP)**

Keep every AI agent and client in sync on one verifiable ledger — no more manual copy-pasting across chats.

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[中文文档](README_ZH.md) · [5-Min Tutorial](docs/TUTORIAL.md) · [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Optional Extension: Field Notes](docs/FIELD_NOTES.md) · [Bilingual Glossary](docs/GLOSSARY.md) · [Migration Guide](docs/MIGRATION.md)

[Codex local plugin](plugins/codex/README.md) · [Research Review](docs/RESEARCH_REVIEW.md) · [Agent workflow](src/research_ledger/data/templates/references/workflow.md)

</div>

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

## Two Drop-In Integration Modes (Skill + MCP)

This repository ships **two drop-in integration modes** powered by the exact same zero-dependency Python engine:
- **Local `Skill` + Git Workflow (`SKILL.md` + `AGENTS.md` + `lab` CLI + Git hooks)**: for multi-agent setups sharing a local workspace or Git repository.
- **Cross-Client `MCP` Server (`research-ledger-mcp`, `stdio` & Streamable HTTP)**: for collaborating across different AI clients (**Antigravity**, **Codex CLI**, **TRAE**, **WorkBuddy**, **DeepSeek Harness**, **Claude Code**, **Cursor**) or across separate machines without a shared folder.

**Multi-project workspaces in 0.4.0.** Open a plugin panel and choose an archive or create one with an empty folder, name and profile. Bind it to the window, the session (when the client supplies a session ID), or the workspace. In a new conversation, an agent can use `binding_resume` to check the approved workspace anchor and resume the archive.

## Architecture Overview

![Codex, Antigravity and the CLI connect to a shared archive](docs/images/architecture-overview-en.svg)

## Proposal Review & Auto-Generated Progress Preview

**1. Pending Proposal Review Card & Auto-Generated `08` Current Progress**

![A pending pilot proposal in the read-only agent panel](docs/images/workflow-preview-en.png)

**2. Proposal states and permissions**

The screenshot shows a pending card in a read-only agent session. A human can approve, defer or dismiss the proposal. Approved changes appear in `08`. If the proposal has changed, `PROPOSAL_STALE` prompts the reviewer to check the diff. Unauthorized approvals return `403`.

> The Codex local plugin and full Antigravity bundle include Field Notes and Research Review. The opt-in instructions below apply to standalone MCP setups. Panel screenshots use synthetic data.

## Optional Extension: Field Notes (On-Demand)

> **Opt-in by design**: By default, `research-ledger-mcp` runs in **`--mode core`** (main Research Ledger only, zero extra tools or panels). Enable **Field Notes** only when you need an informal sidecar for fleeting multi-AI insights.

![Field Notes buckets with one unclassified note](docs/images/field-notes-preview-en.png)

- **Save just the excerpt.** No selection saves to Unclassified. Opening the panel with `note_open` and browsing bucket counts never retrieves past note bodies. Choose a bucket or search to load notes.
- **Zero AI Summary Pollution**: Captures only your verbatim excerpt and short intent into customizable physical buckets (`notes/<bucket>/`), automatically pinned to `ledger_seq` & Git branch, while mechanically rejecting AI summary/analysis fields and locking Sections 1–2 with `immutable_sha256`.
- **Card-Based Bilingual UI (`--lang en` / `--lang zh`)**: Clean two-column quick capture (auto-resets after save), clickable bucket cards with inline edit / safe delete (non-empty buckets prompt before migrating notes to `Archive`), and plain-text note cards stripped of Markdown noise.
- **Strict Isolation**: Never leaks into `08`, `TIMELINE.md`, or `lab export --mode formal`, and returns `403` for `blind_reviewer`.
- **Three Ways to Enable On Demand**:
  1. Run the interactive wizard `lab --root ./my-study setup` to choose language (`en`/`zh`), client, and whether to enable Field Notes;
  2. Pass `--with-notes` (or `--mode full`) alongside the core ledger, or `--mode notes-only` to use Field Notes standalone without `00~08`;
  3. For Antigravity, install the separate optional plugin [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes) (while [plugins/antigravity/research-ledger](plugins/antigravity/research-ledger) stays Core-only). See [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md).

## Optional Extension: Research Review (Read-Only)

**Roadmap and experiments.** Approved plans and their explicit descendants appear on the roadmap. Independent drafts remain under Unlinked, with their runs visible in Experiments. Both runs below finished, but the artifacts await verification and the claims remain unapproved.

![The experiments table shows two finished runs pending verification, with unapproved claims](docs/images/experiments-en.png)

**Research Timeline Replay.** The panel and `TIMELINE.md` share milestones including runs, failure records, backfills and decisions. The ledger is at sequence 6, but the latest milestone is 5 because event 6 registered a metric. [Review guide](docs/RESEARCH_REVIEW.md)

![Timeline replay at event 5 with two batch records and project initialization](docs/images/timeline-en.png)

## Document Skeleton (`00~08` & Profile Mapping)

### Research Profile (`academic-research`, default — `--lang en` or `--lang zh`)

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

### Personal Software Profile (`personal-dev`)

Switch with `--profile personal-dev --lang en` for a lightweight engineering skeleton on the exact same engine:
`00-vision-and-scope.md` · `01-architecture-and-stack.md` · `02-planned-iterations.md` · `03-completed-iterations.md` · `04-known-issues-and-pitfalls.md` · `05-architecture-decisions-adr.md` · `06-current-progress.md` *(auto-generated)*.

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

## Supported Clients

| Client | Transport | Setup Command | Approval Surface |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup` or `lab setup-client antigravity --out-dir ...` (Core: [research-ledger](plugins/antigravity/research-ledger), Optional: [field-notes](plugins/antigravity/research-ledger-field-notes)) | MCP Apps side-pane (`text/html;profile=mcp-app`) + Terminal TUI |
| **OpenAI Codex CLI** | `stdio` / Streamable HTTP | `lab setup-client codex` (`config.toml` + `AGENTS.md`) | Server-side 403 + Terminal `lab review` / Git PR |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae` (`.trae/mcp.json`) | Terminal `lab review` / Git PR |
| **WorkBuddy** | `stdio` / Streamable HTTP | `lab setup-client workbuddy` (Custom connector) | Terminal `lab review` / Git PR |
| **CodeBuddy Code Web UI** | `stdio` / Streamable HTTP | `lab setup-client codebuddy --mode full --with-review` | MCP Apps / `lab review` |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness` (`cordis.patch.yml`) | Terminal `lab review` / Git PR |
| **Claude Code / Cursor / Any MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | Terminal `lab review` / Git PR |

See full configuration details in [docs/CLIENT_SETUP.md](docs/CLIENT_SETUP.md).

## Quick Start

> New to Research Ledger? Follow the [5-Minute Tutorial](docs/TUTORIAL.md) for a step-by-step walkthrough of both the core ledger and the optional Field Notes extension.

```bash
# Install (Python 3.11+, zero runtime dependencies)
pip install -e .

# Run the 30-second self-contained demo (both academic-research & personal-dev)
python examples/run_demo.py
```

**Plugin setup in 0.4.0.** After installing the Python package, follow the [Codex local plugin instructions](plugins/codex/README.md) or build the full Antigravity bundle with `lab setup-client antigravity --multi-project --mode full --with-review --lang en --out-dir ~/.gemini/config/plugins/research-ledger`. Back up any existing configuration first.

Both plugins share three skills and five reference guides. Use `get_plan` to inspect a plan and `draft_plan` to create or update a draft. CLI commands include `lab draft-plan`, `lab record-batch`, `lab record-claim` and `lab call`. [Parameters](src/research_ledger/data/templates/references/tools.md) · [Examples](src/research_ledger/data/templates/references/examples.md)

> Use a new empty folder to avoid overwriting existing README and AGENTS files. For an existing archive, skip initialization and verify its identity with `lab --root ./my-study status`.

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

# 3. Interactive setup wizard: choose language (en/zh), optional extensions (core / +Field Notes / notes-only), and AI client
lab --root ./my-study setup
# Or generate a client config directly with flags (defaults to --mode core):
# lab --root ./my-study setup-client codex --transport stdio --lang en --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang en --with-notes

# 4. Open the zero-port interactive terminal approval panel (local or --remote)
lab --root ./my-study review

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

## Run the Automated Acceptance Suite

```bash
pip install -e ".[dev]"
python -m pytest -v
```

## License

Licensed under **PolyForm Noncommercial License 1.0.0** ([LICENSE](LICENSE)):
- **Free** for personal, academic, research, educational, and noncommercial use.
- **Commercial use is not permitted** without a separate commercial license from the copyright holder.
