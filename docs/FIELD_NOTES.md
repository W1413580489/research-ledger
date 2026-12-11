# Field Notes · 科研现场笔记（Optional Extension / 可选扩展）

> **Opt-in Extension / 按需启用扩展**: Research Ledger MCP defaults to `--mode core` (main ledger only). Enable **Field Notes** only if you want an informal, zero-pollution cognitive sidecar alongside `00~08` — or run it standalone with `--mode notes-only`.

![Field Notes UI Preview](images/field-notes-preview-en.jpg)

**Field Notes** lets you capture fleeting multi-AI insights, counterarguments, paper-writing ammunition, and conditional probe ideas **without interrupting your mainline work or letting AI editorialize your thinking**.

---

## How to Enable On Demand (Choose Language & Modules)

```bash
# Interactive setup wizard: choose language (zh / en), core vs +Field Notes vs notes-only, and client
lab --root ./my-study setup

# Or directly generate client config with opt-in Field Notes:
lab --root ./my-study setup-client codex --lang en --with-notes
lab --root ./my-study setup-client codex --lang zh --mode notes-only

# Antigravity users can install the optional extension plugin independently:
# plugins/antigravity/research-ledger-field-notes/
```

---

## Core Anti-Pollution Guarantees

1. **100% Human-Initiated**: Completely silent during normal work; zero automatic monitoring, zero extra LLM calls.
2. **No AI Summaries at Capture**: `note_capture` mechanically rejects `summary`, `ai_summary`, `interpretation`, `analysis`, `tags`, and `direction_hint` fields on the server.
3. **Immutable Cognitive Snapshot (`immutable_sha256`)**: Every note locks your verbatim intent, verbatim excerpt, verbatim triggering prompts, and an automatic objective snapshot (`ledger_seq`, active plan/dataset, latest batch, Git branch/HEAD, active files) under a SHA-256 integrity hash.
4. **Strict Separation from Formal Ledger**: Notes live in `notes/` (zero approval friction), never appear in `08` or `TIMELINE.md`, never enter `lab export --mode formal`, and are blocked (`403`) for the `blind_reviewer` role.

---

## Customizable Physical Buckets (`notes/buckets.json`)

Every bucket maps 1-to-1 to a physical folder under `notes/<bucket_id>/` (browsable directly in Obsidian, VS Code, or Finder):

- **4 Default Customizable Buckets** (editable, renamable, deletable):
  - `01_support_evidence` (`support` / 支持证据)
  - `02_counter_and_risk` (`counter` / 反例与风险)
  - `03_paper_material` (`paper` / 论文素材)
  - `04_conditional_reserve` (`reserve` / 条件储备)
- **1 Protected System Archive Bucket** (cannot be deleted):
  - `archive_discarded` (`archive` / 归档): non-destructive archive and default safe target when deleting non-empty custom buckets.
- **Custom Buckets**: Click **查看** to view bucket cards, click **+ 新建** (top-right) to create a bucket, or use **编辑 / 删除** directly on each bucket card (deleting a non-empty bucket opens a confirmation dialog and migrates notes safely into `archive_discarded` while preserving their `immutable_sha256` body lock). Also available via MCP (`note_manage_buckets`) or CLI (`lab note bucket add|edit|delete`).

---

## Three Capture Surfaces (All Writing the Same `notes/*.md`)

### 1. Interactive Bilingual Panel (`--lang zh` / `--lang en`)
- **Antigravity (SEP-1865 MCP Apps)**: Install the optional [research-ledger-field-notes](../plugins/antigravity/research-ledger-field-notes) plugin (or pass `--with-notes` / `--mode full`) and open **Field Notes** from the side pane `+` menu or sidebar (`ui://research-ledger/field-notes-panel`).
- **Other Clients (Cursor / TRAE / Codex / Web Chat)**: Run a user-initiated loopback-only (`127.0.0.1`) copy of the exact same responsive UI with per-launch CSRF token protection:
  ```bash
  lab --root ./my-study note ui --lang en   # or --lang zh
  ```
- **Compact Two-Column Capture & Card-Based Browse**: Left column has verbatim excerpt, dynamic bucket chips, and AI source chips (`Claude`, `Gemini`, `GPT`, `DeepSeek`, `Codex`, `Other` + custom input); right column has short intent + save button (automatically resets all fields and buttons after saving). Click **Browse / 查看** for a search-only header, clickable bucket cards with inline **Edit** (blue) / **Delete** (red, with popup confirmation for non-empty buckets), and clean plain-text note cards with red **Archive**.

### 2. In-Chat Verbatim Capture (Any MCP Client)
Ask your agent to save only the specific 2–3 sentences you care about (e.g., *"Save point #3 above into the counter bucket"*). The agent calls `note_capture` with `excerpt_verbatim` and replies with a single confirmation line.

### 3. One-Line Clipboard Capture (Web Chats & Any Window)
Highlight the useful sentences in any browser chat (`Ctrl+C`), then run:
```bash
# Zero-friction dump into default bucket
lab --root ./my-study note clip

# Or specify bucket, AI source, and optional short intent
lab --root ./my-study note clip -b counter -s DeepSeek -m "Useful defense for Discussion"
```

---

## Standalone Mode (`--mode notes-only`)

Want to use Field Notes in a reading folder without initializing `00~08` or `ledger.sqlite`?
```bash
# Standalone MCP server (exposes only the 4 Field Notes tools + side-pane UI)
research-ledger-mcp --root ./my-reading-notes --mode notes-only --lang en --transport stdio

# Generate client config for standalone mode
lab --root ./my-reading-notes setup-client codex --mode notes-only --lang en --transport stdio
```
