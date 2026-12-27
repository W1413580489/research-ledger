# Research Review · 研究复盘扩展（Optional Read-Only Extension）

> **Independent Optional Extension / 独立只读扩展**: **Research Review** installs independently on top of Research Ledger Core without requiring Field Notes. It is strictly read-only: it never reads `notes/`, never modifies `ledger.sqlite` or `00~08`, and never exposes approval or mutation endpoints.

| Live UI with sample data · 实际界面（演示数据） | 中文 | English |
| --- | --- | --- |
| Timeline · 时间线 | [任务](images/review-tasks-zh.png) · [验证组](images/review-groups-zh.png) · [交接](images/review-handoff-zh.png) | [Tasks](images/review-tasks-en.png) · [Groups](images/review-groups-en.png) · [Handoff](images/review-handoff-en.png) |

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

## Grouped timeline index

The shared MCP Apps and local browser panel opens in Tasks. Groups shows each verification group directly. All events follows the original milestone sequence. Expand a task and select a run to inspect its last record, or select an individual status event in the tree. Search expands matching branches without narrowing their totals. Unmarked events stay separate. Previous and next follow matching events in sequence order.

The panel requests `navigation: true` for task names and memberships at the selected sequence. Later events stay reachable as individual nodes. Use `grouped: true` with `at_seq` for a time-bounded index. Original calls omit both flags.

Local Edge screenshots with synthetic data: [tasks](images/timeline-p2-tasks.png) · [expanded](images/timeline-p2-open.png) · [groups](images/timeline-p2-groups.png) · [all events](images/timeline-p2-all.png) · [search](images/timeline-p2-search.png) · [replay](images/timeline-p2-replay.png) · [narrow viewport](images/timeline-p2-mobile.png) · [dark](images/timeline-p2-dark.png)


Available since 0.5.0. Inspect the tool schema first. Existing calls remain unchanged. Pass `{"grouped":true}` to review_timeline, optionally with at_seq. For CLI save this request as UTF-8 query.json and use `lab --root ./my-study call review_timeline --input query.json`. Each item is a standalone event or a task containing groups, runs and original sequences. Query a sequence with grouped omitted for the original replay.

For new runs only, an optional example inside the batch summary is:

```json
{"timeline_group":{"task_title":"Quality checks","group_title":"Replications"}} Before recording, [look up and reuse groups](GROUPS.md) by plan. The server assigns new IDs.
```

Use nonblank titles of at most 160 characters each. Use public display labels without paths or sensitive content. Keep IDs stable across status updates. Plan, dataset and protocol boundaries split tasks. Missing or conflicting labels leave affected events separate. Historical exception counts include recovered runs. Pending counts use the last recorded verification state for each grouped batch. The index grants no approval or citation rights.

旧记录无需补写。分组返回导航索引，按原序号查看历史详情。旧版服务没有 grouped 时使用普通回放。升级时保留本地配置和定制，更新实际运行的服务及独立技能副本，再重启并核对 UUID。

For manual skill installs, update the skill directory and its references together. Regenerate local plugin bundles in a separate folder and review customizations before switching. Restart the actual MCP service and check the tool schema and archive UUID in a new conversation. Remote services must be upgraded by their operator.

### Registering a run / 登记运行

Check `lab --root ./my-study call record_batch --schema` for `summary.timeline_group`. For a development goal, separate builds, regressions and device checks into groups. For a research question, group by experimental design. Use a fresh `batch_id` for each seed, replicate and retry, with its own configuration, status, versions and evidence.

Merge the tag into the existing summary before hashing the manifest or running reconcile. Keep evidence URIs and validation metadata. Call list_timeline_groups with plan_id before tagging a new run in summary.timeline_group. Reuse task_id and group_id in the same dataset and protocol. For new entries supply titles and let the server assign IDs. Keep each run separate. Omit tags on same-manifest status changes, unknown membership or unsupported servers. Never confirm merges for the user. Never replay an old write to add a tag. Omit the field on older servers or when membership is uncertain.

先用 `lab --root ./my-study call record_batch --schema` 查看 `summary` 是否支持 `timeline_group`。工程按开发目标建任务，构建、回归、实机各用一组。科研按研究问题建任务，组对应实验设计。不同随机种子、重复实验和重试各用独立的 `batch_id`，保留各自配置、状态、版本和证据。

首次对账或计算清单哈希前合并标签，保留证据和验证范围。新运行登记前必须先查 list_timeline_groups(plan_id)。同数据和协议下优先在 summary.timeline_group 复用 task_id 和 group_id。新建只给标题，由服务端分配 ID。每次运行单独登记。同批次同清单更新状态、归属不明或旧服务不支持时省略标签。不得代替用户确认合并。不要为分组重写旧清单。

## History preview

[Desktop example](images/timeline-p4-zh.png) and [mobile example](images/timeline-p4-en.png) use synthetic data. Open **Timeline → History preview** for the current archive. Click a run to inspect its original event. For a historical cutoff use `review_timeline({"history_preview":true,"at_seq":42})` separately from grouped or navigation. Omit at_seq for current results. Older services without this option retain ordinary replay. Blind reviewers cannot request the preview.

A candidate contains at least two untagged runs with matching plan, dataset, protocol and configuration fields. Two missing values can match. Verify the actual purpose, versions and evidence yourself. IDs, filenames and dates are never used to infer a shared task. Exceptions count distinct runs ever interrupted or failed, including verification failures. Pending counts use the latest status. A conflicting or incomplete history stays separate. Choose all or a subset of one candidate. Keep labels public and stable.

### Local confirmation

The panel and MCP preview are read only. Since `0.5.1`, you can confirm or undo history links in two ways:

1. **Local desktop window (Recommended)**: Run `lab --root ./my-study review --gui`, switch to the **历史分组整理** tab, check the runs to group, pick an existing task/group or enter new titles, and confirm or undo directly.
2. **Interactive local terminal**: Click **Copy confirm command** (or **Copy undo command**) inside History preview and run it locally — when `--tag` is omitted, `lab history-link` prompts you to reuse an existing task/group or type new titles and assigns stable `tt-`/`tg-` IDs automatically. You can still pass `--tag tag.json` for scripted confirmation:

```json
{"task_id":"replay","task_title":"Timeline replay","group_id":"desktop","group_title":"Desktop regression"}
```

```shell
lab --root ./my-study history-link
# Interactive mode (0.5.1+, no tag.json required):
lab --root ./my-study --expect-project rlid-example history-link --at-seq 42 --batch run-01 --batch run-02
# Or explicit tag file:
lab --root ./my-study --expect-project rlid-example history-link --at-seq 42 --batch run-01 --batch run-02 --tag tag.json
lab --root ./my-study --expect-project rlid-example history-link --at-seq 43 --undo ev-example
```

Check the UUID, batch IDs, source event IDs, counts and labels before typing `LINK`. Press Enter to cancel. To undo, use the latest selected_seq and link_event_id from active_links and type `UNLINK`. A stale selection requires a fresh preview. Both actions append one navigation event without editing original summaries, verification or evidence. Existing Markdown views refresh on the next normal render. New status events do not inherit historical links. If a batch becomes partially linked, undo the old link and review the new candidate. A link grants no approval, citation or release rights.

### 历史整理与撤销

在时间线点击「历史整理预览」，查看当前档案的候选、成员、曾异常次数、工件待校验数量、未归类原因和生效中的关联。点击批次可回看原事件。按历史序号查询时单独使用上面的 history_preview 参数。候选至少含两次未标注运行，仅比较计划、数据、协议和配置字段。两边都缺失也可能相同，仍须人工核对实际目标与版本。

面板和 MCP 只读。`0.5.1` 起支持两种本地确认方式：① 运行 `lab --root ./my-study review --gui`，切到「历史分组整理」页签直接勾选运行、选择或新建任务与验证组并确认/撤销；② 点击预览卡片中的「复制本地确认命令」或「复制撤销命令」在交互终端执行（省略 `--tag` 时终端会引导选择已有任务/验证组或输入新名称并自动生成稳定 ID，也可继续传 `--tag tag.json`）。核对成员、事件 ID、数量与标签后输入 `LINK`（或撤销时输入 `UNLINK`），直接回车取消。出现并发变化时重新预览。

原始摘要、证据、核验和审批状态保持不变。Markdown 在下一次正常 render 时刷新。后续状态事件不会自动纳入已有历史关联。如果只关联了部分记录，请先撤销旧关联，再核对新候选。

## Task handoff

Use **Timeline → Handoff** for the current archive. [Desktop](images/timeline-p5-zh.png) and [narrow screen](images/timeline-p5-en.png) examples use synthetic data. Click a sequence for replay or an evidence URI for the authorized source. Opening the panel can load full replay separately. To limit context in a new conversation, request the summary directly.

Check `lab --root ./my-study call review_timeline --schema` for `handoff`. Save one of the following JSON objects as UTF-8 query.json and use `lab --root ./my-study --expect-project UUID call review_timeline --input query.json`. Substitute the confirmed UUID, task, plan and cutoff.

```json
{"handoff":true}
```

```json
{"handoff":true,"plan_id":"demo","task_id":"task-0","at_seq":180}
```

The unfiltered response includes ungrouped runs separately. Exact task and plan filters return matching scopes only. Same IDs under different datasets or protocols stay separate. Archive-wide warning counts remain visible. Use handoff separately from navigation, grouped and history_preview. Older servers use ordinary replay. No option changes the default response.

- `selected_seq` is the last included event. Dates and first/last sequence numbers describe batch registrations and status updates. Links and risk updates can arrive later.
- `exception_runs` includes recovered runs. `attention` lists current exceptions, pending checks, running batches, failures awaiting investigation or mitigation, open conflicts and claim restrictions. Categories overlap and count different objects. A resolved conflict can leave a claim on hold. Check the original decision before use.
- Each category links up to three sequences. Claim links identify the claim record, whose status can change later. Evidence links are up to three distinct registered URIs in lexical order, filtered by role at the cutoff. No visible link proves neither absence nor validity. The handoff contains no evidence contents and confers no citation permission.
- Review `archive_unassigned_alerts` and `ungrouped` before narrowing the scope. Consult the original timeline for decisions, discussions and risks without structured records. [Measurements](HANDOFF_BENCHMARK.md) cover serialized responses only.

### 交接摘要使用说明

面板默认查看当前档案，点击序号回放，点击证据链接查看授权内容。新会话若只需摘要，先确认工具声明支持 handoff，再单独使用上方第一个请求。查看未归组运行和未能关联至批次的提醒后，可按第二个示例筛选。省略 at_seq 读取最新事件，显式截止序号不会带入后来的关联、撤销或证据。旧服务沿用普通回放。

时间范围是批次登记和状态更新的时间。曾异常包含后来恢复的运行，当前异常取最后一次状态。工件待校验、失败、冲突和引用限制可能重叠，不能相加当作失败批次数。每类最多三个序号，结论序号指向原记录，核准情况须复查后续裁决。可见证据按 URI 排序，最多返回三个入口。没有可见链接不能证明没有证据。交接摘要不覆盖自由文本中的所有风险，不改变核准、引用或发布权限。

### Timeline navigation / 时间线导航

The three timeline modes stay inside the Timeline tab. Tasks and groups open on demand. Long lists page locally in blocks of 60. Broad searches keep branches collapsed. The default replay response still includes the complete timeline.

顶栏保留路线、时间线和实验对比。时间线内部切换项目历程、实验与验收、全部记录。任务和验证组默认折叠。超过 24 个顶层条目时默认收起非当前月份。每个月份、展开分支和运行列表超过 60 项时分页，翻页替换该列表的当前页。搜索覆盖所有已加载记录，超过 60 个匹配时保留折叠。[长列表示例](images/timeline-p7-pages.png)

分组使用明确的计划、数据、协议和任务标识。相同标题配不同 ID 会拆分，历史中同一 ID 使用不同标题或标签不全时可能单列。新登记请先查再复用。同批次同清单状态更新自动继承。历史回放使用所选序号当时的分组和标题，后续事件可逐条访问。可用历史整理预览检查未归组原因，已标注但互相冲突的记录不能直接用历史关联覆盖。
