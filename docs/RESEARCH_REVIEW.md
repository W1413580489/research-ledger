# Research Review · 研究复盘扩展（Optional Read-Only Extension）

> **Independent Optional Extension / 独立只读扩展**: **Research Review** installs independently on top of Research Ledger Core without requiring Field Notes. It is strictly read-only: it never reads `notes/`, never modifies `ledger.sqlite` or `00~08`, and never exposes approval or mutation endpoints.

## Three Direct-Entry Views

Opening Research Review enters one of three views directly (no dashboard home page, file manager, editor, or chat window):

1. **Research Roadmap Evolution (`#roadmap`)**:
   - Opens directly to a full-canvas **2D branch graph** with pan, zoom, and **Back to Mainline (`回到主线`)** controls. Nodes show only typed markers (objective spine aligned to `08`, explicit `derived_from` branches, dashed `supersedes`, pivot diamond `◆`, stopped cross `⊗`, current ring `◎`) and compact title boxes (max 2 lines, full title on hover/focus/click). Plans are never auto-elected as current mainline by recency or status, approval-time objectives are shown as context metadata rather than derivation edges, and missing initial objective/plan summaries are never backfilled with later objectives. Large graphs fold secondary explicitly-parented leaf records with expandable counts.
   - Strictly separates **Baseline Usage Status (`08`)** from **Decision Record Status (`07`)**: checks `dataset_ref` and `protocol_ref` independently against `08`, marking partial matches explicitly (never labeling the whole freeze as active) and keeping historical decisions intact without auto-revoking them.
   - Clicking any node highlights its explicit ancestor/descendant path and opens a right-side detail & collapsible provenance drawer (showing before/after pivot content, rationale, batches, failures, and `00~08`/`ev://` links) while restoring viewport, fold state, and focus on close. Items without explicit recorded linkage remain in a detached **Unlinked (`未关联`)** bar.

2. **Research Timeline Replay (`#timeline`)**:
   - Uses a **split vertical timeline** (1/3 left timeline, 2/3 right reading pane on desktop; master-detail with back button on narrow screens) with independent scrolling and auto-selection of the latest milestone on entry. The panel and `TIMELINE.md` include the same milestones, including batch records, failures, backfills and decisions. Draft edits and ordinary claim registrations can advance the ledger beyond the last milestone.
   - Left pane groups milestones into collapsible **consecutive Year-Month segments** strictly preserving authoritative `ledger_seq` order (cross-month backfills and missing dates stay in their exact ledger position; same-day items preserve `#seq`; titles wrap naturally).
   - Right pane shows the recorded summary or decision rationale at that moment, **State at `#seq` (`当时现场`)** with zero future leakage, **Later Changes (`后来发生的变化`)** with one-click jump-to-decision and return history, and explicit **Cannot Reconstruct (`无法还原`)** markers for unversioned working-writable docs (`02`, etc.) without substituting current files.

3. **Experiments Panorama & Unified Side-by-Side Comparison (`#experiments`)**:
   - Switches seamlessly between **Panorama (`全景`)** and **Table (`表格`)** without losing filters, time granularity, or selected batches.
   - Panorama renders a **proportional equal-width time axis** (`日` / `周` / `月`) explicitly labeled by `recorded_at` (`入账时间 →`), preserving empty time gaps, freezing left lane labels and top time headers, keeping `时间未知` in a dedicated rightmost column and `未关联` in a bottom row. Low-density cells show concise cards (explicit recorded name if any, batch ID, single result or `多项结果`); high-density cells collapse into expandable `N 批 展开 ▾` aggregates that cannot be added directly to comparison.
   - Strictly separates all four core **Execution Status** values (`●` 运行结束 / `◐` 运行中 / `⏸` 中断待续 / `×` 运行异常; unknown codes remain raw and flagged unrecognized) and **Citability Status** (order-independent `no_claims` / single `claim_status` / `mixed_with_hold` / `mixed`, visually distinguishing `citable` from `citable_restricted` and expanding per-status counts), using authoritative `vocab.json` enums and read-only `display_terms`. Clearly counts any selected batches hidden by active filters, and separates hidden restricted evidence from unrecorded evidence.
   - **Unified Comparison** places **Run Conditions (`运行条件`)** (including `design_*` vs `actual_*` separation where `方案记录，批次未记录` never passes actual checks, plus honest raw `批次摘要（05）`) and **Results & Citability (`结果与引用状态`)** in one shared-column table with sticky field column and headers, structured per-batch comparability vs citation-restriction notices, switchable **Baseline (`基准`)** preserving focus, **Diff-Only (`仅显示差异`)** keeping `未记录` rows, strict pairwise delta eligibility (identical `evidence_version`, unique active claim, no open conflict, verified artifacts, primary `citable`, unambiguous units/scales — never polluted by a 3rd batch), and safe same-group bar charts (suppressed for negative/all-zero/non-comparable values, never ranking).

## How to Launch

### Local Browser Window (B+C Loopback Service)

```bash
# Reuse an existing verified instance for this project or cold-start on demand
lab --root ./my-study review-ui --open

# Check status or stop manually
lab --root ./my-study review-ui --status
lab --root ./my-study review-ui --stop

# Generate a no-terminal click-to-launch shortcut (.pyw on Windows, .command/.sh on Unix)
lab --root ./my-study review-ui --create-launcher ./launchers
```

- Listens strictly on `127.0.0.1`, validates `Host`, `Origin`, short-lived `HttpOnly; SameSite=Strict` session cookies, CSRF tokens, and project identity, and exits automatically after idle timeout with no active pages.
- Zero external CDN, zero network calls to external platforms, zero LLM calls for browsing/filtering/comparison/replay.

### Optional MCP Apps Panel

```bash
# Standalone read-only Research Review MCP server
research-ledger-mcp --root ./my-study --mode review-only --lang zh --transport stdio

# Or alongside core ledger
research-ledger-mcp --root ./my-study --mode core --with-review --lang zh --transport stdio
```

Antigravity users can install `plugins/antigravity/research-ledger-review/` independently of both Core and Field Notes. Removing the extension leaves all project files, ledger history, and Field Notes untouched.
