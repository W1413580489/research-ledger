<div align="center">

# Research Ledger

**Multi-Agent Lab Notebook & Cross-Client Handoff Kit**

Ships with **Local Skill + Git Guardrails** & **Cross-Client MCP Server** (`stdio` / Streamable HTTP)

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[中文文档](README_ZH.md) · [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Bilingual Glossary](docs/GLOSSARY.md) · [Migration Guide](docs/MIGRATION.md)

</div>

---

## What Is This? (Skill + MCP Included)

This repository packages two ready-to-use collaboration modes built on the same zero-dependency Python core:
- **Local Workspace Mode (`Skill + Git Template + CLI`)** — for multi-agent workflows sharing a local repository.
- **Cross-Client Mode (Standard `MCP Server`)** — for working across separate AI clients or machines without a shared folder (**Antigravity**, **Codex CLI**, **TRAE**, **WorkBuddy**, **DeepSeek Harness**, **Claude Code**, **Cursor**).

### Why Build It?

When running long-horizon research experiments or iterative software projects across multiple AI sessions and clients, researchers and developers quickly get stuck manually relaying context between agents. Conversations drift from ground truth, agents overwrite historical logs, brainstorms blur into binding decisions, and fresh sessions keep repeating dead ends.

**Research Ledger** turns scattered runs and decisions into a verifiable, single-source-of-truth project record:

- **For Research & Paper Experiments (`academic-research` profile)**:
  - **Paper Drafting Support**: Separates run status from claim citability — writing agents only cite verified, approved numbers (explicitly avoiding `unapproved` or `citation_hold` metrics), with every table figure traceable back to its frozen dataset, artifact hash, and adjudication record.
  - **Research Retrospectives & Independent Review**: Preserves initial plans, frozen pools, negative results, post-hoc validity downgrades, and decision rationales without overwriting history, and exports self-contained review packages with zero broken links or host-specific paths.
  - **Next-Round Experiment Design**: Records failures, below-threshold pending-review findings, and abandoned approaches with explicit attribution states so newly handed-off agents can design the next iteration from a single auto-generated `08 Current Progress` view without re-proposing debunked ideas.
- **For Personal & Engineering Projects (`personal-dev` profile)**:
  - Switch via `--profile personal-dev` to get a lightweight multi-agent handoff hub tracking project vision, Architecture Decision Records (ADRs), planned vs. verified iterations, and known pitfalls.

## Architecture Overview

![Research Ledger Architecture](docs/images/architecture-overview-en.jpg)

## Proposal Review & Auto-Generated Progress Preview

![Proposal Review and 08 Current Progress](docs/images/workflow-preview-en.jpg)

## Document Skeleton (`00~08` & Profile Mapping)

### Research Profile (`academic-research`, default)

Every workspace combines unnumbered auto-generated entrypoints, the fixed `00~08` core research documents, optional project-specific appendices, and read-only evidence:

| File | Purpose | Write Rule |
| --- | --- | --- |
| `AGENTS.md` | Multi-agent operating rules, guardrails, and handoff checklist | Fixed Spec |
| `README.md` | Navigation index, verified relative links, and registered evidence overview | Generated (Read-Only) |
| `TIMELINE.md` | Chronological milestone and evolution timeline across all phases | Generated (Read-Only) |
| `00-研究计划.md` *(00 Research Plan)* | Initial project roadmap, milestones, and approved scope revisions | Append-Only *(active pointer gated)* |
| `01-核心研究目的.md` *(01 Core Objectives)* | Research questions, hypotheses, and explanation boundaries | Append-Only *(active pointer gated)* |
| `02-相关文献.md` *(02 Related Literature)* | Literature notes, method comparisons, and citation traceability | Working (Writable) |
| `03-数据集来源及预处理.md` *(03 Datasets & Preprocessing)* | Frozen dataset manifests, inclusion/exclusion rules, SHA-256 versions & isolation | Append-Only *(version switch gated)* |
| `04-待开展实验及具体设计.md` *(04 Planned Experiments)* | Draft ideas (`working_writable`) + frozen specs with pre-registered thresholds (`append_only` forks) | Sectioned *(freeze gated)* |
| `05-已完成实验配置及结果路径.md` *(05 Completed Experiments)* | Objective run ledger with Batch (`execution`/`verification`) & Claim 5-tuple citability | Append-Only |
| `06-失败实验负面结果及原因.md` *(06 Failures & Negative Findings)* | Tech failures, neutral below-threshold review items, validity downgrades & abandoned routes | Append-Only *(linked to `05`)* |
| `07-重要决策修改记录.md` *(07 Key Decisions)* | Auto-generated status index at top + append-only decision body below (zero double-approval) | Hybrid *(Index Read-Only + Body Append-Only)* |
| `08-当前研究进度.md` *(08 Current Progress)* | **Single active entry point**: `ledger_seq`, active versions, scoped conflicts, citable & held claims | Generated (Read-Only) |
| `appendices/` | Optional project-specific documents (naming tables, protocols, independent audits) | Optional |
| `evidence/` | Immutable raw artifacts (`runs/`, `datasets/`, `audits/`) referenced via `ev://` or relative paths | Read-Only Archive |

### Personal Software Profile (`personal-dev`)

Switch with `--profile personal-dev` to use a lightweight software engineering skeleton on the exact same engine:
`00-项目愿景与范围.md` (Vision & Scope) · `01-架构与技术选型.md` (Architecture) · `02-待开发迭代与设计.md` (Planned Iterations) · `03-已完成迭代与测试验证.md` (Completed Iterations & Tests) · `04-已知缺陷与避坑录.md` (Known Issues & Pitfalls) · `05-重要架构决策ADR.md` (Architecture Decision Records) · `06-当前项目进度.md` (Current Progress, auto-generated).

## Core Capabilities

| Capability | Design Guarantee |
| --- | --- |
| **Single Authority Ordering** | Choose `git_main_authority` (branches commit immutable `.research-lab/events/*.json`; local `.sqlite` is `.gitignore`d & deterministically rebuilt from `main`) or `mcp_server_authority` (central SQLite single-transaction ordering + offline `outbox` ACK sync). |
| **Zero Double-Approval & TOCTOU Guard** | Document write rules (`generated_readonly`, `working_writable`, `append_only`) are decoupled from the 4 gated events. Approvals bind `content_sha256` + `grant_scope`; mid-flight edits raise `PROPOSAL_STALE` with an exact field diff. History backfills & re-syncing approved records require zero re-approval. |
| **Batch vs. Claim 5-Tuple Lineage** | `Batch` holds engineering state (`execution_status`, `verification_status`). `Claim` holds citability (`unapproved`, `citable`, `citable_restricted`, `citation_hold`, `superseded`, `revoked`) keyed by `(pool, comparison, metric, evidence_version, batch)`. Corrections cascade strictly along `derived_from` edges. |
| **Neutral Threshold Checks** | Results below a pre-registered threshold emit a neutral `below_threshold_pending_review` fact (`uninvestigated`) — never auto-labeling a method as invalid. |
| **Scoped Conflict Isolation** | Conflicting submissions attach to a `scope_key`, stay transparently visible in `08`, and never block unrelated modules or out-of-scope formal review-pack exports. |
| **20 MB Tiered Evidence + 5 Defenses** | Core artifacts (`<= 20 MB`) auto-upload to content-addressed storage (`hosted_available`); heavy raw files (`> 20 MB`) stay `local_only` with precomputed summaries until pushed via `lab evidence push`. Enforces logical `ev://` IDs only, upload secret scanning, role visibility isolation (`public` / `holdout_isolated` / `blind_restricted`), 32 KB slice cap & binary summary-only guard, and untrusted external data boundary envelopes. |
| **Zero Extra LLM Calls** | Batch ingestion, hashing, threshold checks, reconciliation, view rendering (`08`, `README.md`, `TIMELINE.md`, `07` index), and review-pack export are 100% deterministic scripts. |

## Supported Clients

| Client | Transport | Setup Command | Approval Surface |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup-client antigravity --out-dir ...` (or use `plugins/antigravity/research-ledger/`) | MCP Apps side-pane (`text/html;profile=mcp-app`) + Terminal TUI |
| **OpenAI Codex CLI** | `stdio` / Streamable HTTP | `lab setup-client codex` (`config.toml` + `AGENTS.md`) | Server-side 403 + Terminal `lab review` / Git PR |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae` (`.trae/mcp.json`) | Terminal `lab review` / Git PR |
| **WorkBuddy** | `stdio` / Streamable HTTP | `lab setup-client workbuddy` (`.workbuddy/mcp.json`) | Terminal `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness` (`cordis.patch.yml`) | Terminal `lab review` / Git PR |
| **Claude Code / Cursor / Any MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | Terminal `lab review` / Git PR |

See full configuration details in [docs/CLIENT_SETUP.md](docs/CLIENT_SETUP.md).

## Quick Start

```bash
# Install (Python 3.11+, zero runtime dependencies)
pip install -e .

# Run the 30-second self-contained demo (both academic-research & personal-dev)
python examples/run_demo.py
```

Initialize your own project:

```bash
# 1. Initialize a project (use --profile personal-dev for software projects)
lab --root ./my-study init \
  --name "Sample Benchmark Study" \
  --objective "Evaluate evidence-grounded verification under fixed budgets" \
  --plan "Stage 1 freeze suite -> Stage 2 run batches -> Stage 3 adjudicate & export" \
  --profile academic-research \
  --authority git_main_authority

# 2. Generate per-role MCP auth tokens (gitignored automatically)
lab --root ./my-study auth init

# 3. Generate verified configuration for your AI client
lab --root ./my-study setup-client codex --transport stdio

# 4. Open the zero-port interactive terminal approval panel (local or --remote)
lab --root ./my-study review

# 5. Reconcile manifests (0 LLM calls) & export a validated review package
lab --root ./my-study reconcile
lab --root ./my-study export --out ./review-pack --mode formal

# 6. Start the MCP server (stdio or Streamable HTTP 2025-03-26)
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
