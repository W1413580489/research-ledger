# 分组管理 / Timeline groups

## 先查再登记

在当前档案内调用 `list_timeline_groups`，或将以下内容保存到 query.json 后运行 `lab --root ./my-study call list_timeline_groups --input query.json`。

```json
{"plan_id":"demo","limit":10}
```

默认按最近批次活动返回 10 组，最多 50 组。成员数按独立批次计算。has_more 为真时可增大 limit，更早的 ID 可从完整分组回放取得。查询不附带证据、运行明细或种子，也不扩充 get_current_status。

按计划、数据和协议核对归属。以下三行分别演示复用已有组、任务下新建组、新建任务。示例 ID 必须换成查询结果。只把相应字段合入新清单的 summary，保留证据与原有字段。

```jsonl
{"timeline_group":{"task_id":"tt-example","group_id":"tg-example"}}
{"timeline_group":{"task_id":"tt-example","group_title":"实机验证"}}
{"timeline_group":{"task_title":"登录修复","group_title":"回归测试"}}
```

仅提供任务标题时使用 General 组。服务端在同一写事务内按层级核对名称，统一全半角、大小写，忽略空白、短横线和下划线。24 小时内唯一同名项复用 ID，过期或有歧义需明确 ID。不同目标请使用有区分度的标题。兼容旧客户端自带四字段标签，旧式自定义 ID 仍可能造成碎裂。

同一计划、批次和清单摘要的后续状态可以省略标签。错误归属保留原标签并返回 timeline_group_conflict。conflict_count 统计实际入账的冲突事件，完全重复的上报不追加事件。每次重试实验、不同种子或重复实验仍各用独立 batch_id。历史整理的原事件关联不会自动扩展到未选事件。

possible_duplicates 是本次 groups 数组的下标对，从 0 开始。只比较返回页内活动相距不超过 7 天的任务和组标题，含少量中英同义词。科研档案另要求协议明确且每组具有同一可核对的种子（summary.seed 或 random_seed）。不同种子的独立运行可以按设计共用一个组，此限制针对两个已有组的重复提示与合并。

## 查询成本

开发版合成测试使用 SQLite 内存库、单计划、100 个任务、500 个验证组，每次运行一条事件，无历史编辑。默认取最近 10 组，连续查询 5 次，取中位数。1,000 次运行用时 17.1 ms，紧凑 JSON 为 2,209 字节。10,000 次运行用时 178.5 ms，返回 2,230 字节。该测量只覆盖服务内查询，未计磁盘、MCP 传输、页面渲染或写入。返回条数有上限，服务仍扫描批次与历史关联事件来识别跨计划冲突，处理成本随历史增长。此查询由 Agent 主动调用，面板滚动不触发。

## 本地人工确认

先运行 `lab --root ./my-study history-link`，核对 UUID 和最新序号。将实际范围与 ID 填入 edit.json，缺失的数据或协议写 null。

```json
{"operation":"rename_group","plan_id":"demo","dataset_ref":null,"protocol_ref":null,"task_id":"tt-example","group_id":"tg-example","title":"桌面回归"}
```

任务改名使用 rename_task，覆盖该范围内整个任务。合并使用 merge，把 title 换成 target_task_id 和 target_group_id。源组已确认的批次在导航中归到目标组。后续新运行应使用目标 ID。

```sh
lab --root ./my-study --expect-project UUID history-link --at-seq SEQ --edit edit.json
lab --root ./my-study --expect-project UUID history-link --at-seq NEW_SEQ --undo LINK_EVENT_ID
```

由用户在交互终端核对成员并按提示确认。序号变化后重新预览，有重叠时先撤销后续操作。操作追加事件，旧清单、旧摘要、核验和证据保持原样。历史回放采用截止序号当时的标题和归属。

## Agent workflow

Call list_timeline_groups with plan_id before tagging a new run in summary.timeline_group. Reuse task_id and group_id in the same dataset and protocol. For new entries supply titles and let the server assign IDs. Keep each run separate. Omit tags on same-manifest status changes, unknown membership or unsupported servers. Never confirm merges for the user.

Use the query and examples above. Results are limited to 1–50 groups, default 10. The server reuses an unambiguous normalized name active within 24 hours. Older or ambiguous names require explicit IDs. Duplicate hints use zero-based pairs within the returned page and a seven-day window. Academic hints and group merges require matching known protocol and seed. Only the local interactive history-link command can confirm edits. Use rename_task or rename_group with title, or merge with target_task_id and target_group_id instead of title. Supply null for absent scope values. Replay respects the selected sequence. Undo overlapping operations newest first.
