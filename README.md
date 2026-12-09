<div align="center">

# Research Ledger

**Multi-Agent Research & Project Governance Engine**

Single-Transaction SQLite Authority · Role-Isolated MCP · Content-Bound Approvals · Deterministic Views

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/runtime%20deps-zero-10B981)](#quick-start)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[中文文档](README_ZH.md) · [Multi-Client Setup](docs/CLIENT_SETUP.md) · [Bilingual Glossary](docs/GLOSSARY.md) · [Migration Guide](docs/MIGRATION.md)

</div>

---

**Research Ledger** solves context drift, overwritten experiment history, unverified verbal claims, and broken local links when collaborating across multiple AI agent sessions or heterogeneous clients (**Antigravity**, **Codex CLI**, **TRAE**, **WorkBuddy**, **DeepSeek Harness**, **Claude Code**, **Cursor**).

It ships with two pluggable domain profiles sharing the exact same zero-dependency Python engine:
- **`academic-research`**: Full `00~08` research skeleton with dataset freeze gates, pre-registered thresholds, claim lineage, and blind-review isolation.
- **`personal-dev`**: Lightweight `00~06` software engineering skeleton (vision, architecture, ADRs, iterations, known pitfalls, current progress).

## Architecture Overview

![Research Ledger Architecture](docs/images/architecture-overview-en.jpg)

## Proposal Review & Auto-Generated Progress Preview

![Proposal Review and 08 Current Progress](docs/images/workflow-preview-en.jpg)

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
