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

- **Unclassified** (protected system bucket). Omit the bucket to use it. Previous notes and custom buckets keep their meaning, even if their IDs collide with the new default.
- **4 Default Customizable Buckets** (editable, renamable, deletable):
  - `01_support_evidence` (`support` / 支持证据)
  - `02_counter_and_risk` (`counter` / 反例与风险)
  - `03_paper_material` (`paper` / 论文素材)
  - `04_conditional_reserve` (`reserve` / 条件储备)
- **Archive** (cannot be deleted):
  - `archive_discarded` (`archive` / 归档): non-destructive archive and default safe target when deleting non-empty custom buckets.
- **Custom Buckets**: Click **查看** to view bucket cards, click **+ 新建** (top-right) to create a bucket, or use **编辑 / 删除** directly on each bucket card (deleting a non-empty bucket opens a confirmation dialog and migrates notes safely into `archive_discarded` while preserving their `immutable_sha256` body lock). Also available via MCP (`note_manage_buckets`) or CLI (`lab note bucket add|edit|delete`).

---

## Opening, reading and interpreting notes

Use `note_open` with `{}` to launch the panel. Refresh the host tool list after upgrading. The Antigravity side pane and global entrypoints moved from `note_pull` to `note_open`. Opening returns only a panel identifier. The view lists buckets and counts via `note_manage_buckets` after the MCP Apps handshake. **Browse** shows these cards first. Opening a bucket or searching requests the matching notes. An explicit `note_pull({})` still reads the latest notes for existing clients.

Paste an excerpt and save without categorizing it. Leave unstated intent blank. If available and permitted, one exact triggering question may be supplied through `user_prompts_verbatim` or `--prompt`. The panel does not collect conversations. Only provide analysis on request and identify it as a current suggestion. Never infer why the user saved an excerpt.

Both panels use the [MCP Apps UI handshake](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx) version `2026-01-26` with host tool support (`serverTools`). The MCP transport version is separate. If the host cannot run the panel, the CLI and plain MCP tools remain usable.

## Three Ways to Capture (All Writing the Same `notes/*.md`)

### 1. Native MCP Apps Side-Pane Panel (Antigravity, `--lang zh` / `--lang en`)
- Install the optional [research-ledger-field-notes](../plugins/antigravity/research-ledger-field-notes) plugin (or pass `--with-notes` / `--mode full`) and open **Field Notes** from the side pane `+` menu or sidebar (`ui://research-ledger/field-notes-panel`).
- **Compact Two-Column Capture & Card-Based Browse**: Left column has verbatim excerpt, dynamic bucket chips, and AI source chips (`Claude`, `Gemini`, `GPT`, `DeepSeek`, `Codex`, `Other` + custom input); right column has short intent + save button (automatically resets all fields and buttons after saving). Click **Browse / 查看** for a search-only header, clickable bucket cards with inline **Edit** (blue) / **Delete** (red, with popup confirmation for non-empty buckets), and clean plain-text note cards with red **Archive**.

### 2. In-Chat Verbatim Capture (Any MCP Client)
Paste or point to only the specific 2–3 sentences you care about in your main agent chat (e.g., *"Save point #3 above into the counter bucket"*). The agent calls `note_capture` with `excerpt_verbatim` and replies with a single confirmation line.

### 3. One-Line Clipboard Capture (`lab note clip`)
Highlight the useful sentences anywhere (`Ctrl+C`), then run:
```bash
# Save directly to Unclassified
lab --root ./my-study note clip

# Or specify bucket, AI source, and optional short intent
lab --root ./my-study note clip -b counter -s DeepSeek -m "Useful defense for Discussion"
```

---

## Standalone Mode (`--mode notes-only`)

Want to use Field Notes in a reading folder without initializing `00~08` or `ledger.sqlite`?
```bash
# Standalone MCP server (exposes only the 5 Field Notes tools + side-pane UI)
research-ledger-mcp --root ./my-reading-notes --mode notes-only --lang en --transport stdio

# Generate client config for standalone mode
lab --root ./my-reading-notes setup-client codex --mode notes-only --lang en --transport stdio
```

---

## Local Browser Window (B+C Loopback Service for WorkBuddy, TraeWork & Desktop Browsers)

For desktop clients without native MCP Apps panes (or as a standalone browser fallback), use the B+C loopback UI service sharing the exact same single-file UI and `notes/` storage:

```bash
# Reuse an existing verified instance for this user + project, or cold-start on demand
lab --root ./my-study note ui --open

# Check running status or stop manually
lab --root ./my-study note ui --status
lab --root ./my-study note ui --stop

# Create a click-to-launch no-terminal shortcut (.pyw / .command / .sh)
lab --root ./my-study note ui --create-launcher ./launchers
```

- **B (Reuse) + C (On-demand)**: Reuses a verified `127.0.0.1` instance for the same user and project (never connects across projects or to unknown services on port collision), and exits automatically when idle with no active tabs or in-flight writes.
- **Security & Draft Safety**: Validates `Host`, `Origin`, `HttpOnly; SameSite=Strict` short-lived session cookie, in-memory CSRF token, and project identity (no secrets in URLs, logs, or project directories). Preserves unsaved drafts on disconnect or permission denial and never auto-resends duplicate saves.
- **OpenAI / CodeBuddy MCP Apps**: `note_open` declares `ui.resourceUri`, `com.google.antigravity/ui` (`aux_pane`, `global`), and `openai/ui` (`thread`, `global`). Offline protocol handshake and metadata tests pass; real-host behavior on OpenAI desktop / CodeBuddy Web UI remains subject to client-side verification.
