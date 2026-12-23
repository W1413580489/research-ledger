# 调用方式与必要字段

以下名称对应 MCP 工具。配套本地 CLI 0.4.2 提供同一组常用操作。以已安装版本的 schema 为准。

## 本地 CLI

将下例中的 lab 换成用户指定或本插件配套的可执行文件。PowerShell 可用变量避免重复路径。先核对 status 输出和用户指定档案，再构造参数。不要把示例占位符原样写入。

```powershell
$lab = 'lab'
$root = '档案目录'
& $lab --root $root status
$target = @('--root',$root,'--expect-project','已核实的UUID')
& $lab @target call get_current_status
& $lab @target draft-plan --schema
& $lab @target draft-plan --input plan.json
& $lab @target call get_plan --input lookup.json
& $lab @target reconcile
& $lab @target render
```

lab call 工具名 --schema 只打印定义。用 --input 文件名 传一个 UTF-8 JSON 对象，无参数调用省略 --input。终端支持 UTF-8 时也可用 --input - 读标准输入。lab call --help 列出可用工具。draft-plan、record-batch、record-claim 分别等价于 call draft_plan、call record_batch、call record_claim。其他原生命令如 evidence register、reconcile、render 直接作为子命令。任何错误先核对退出码和读回，勿当成功。CLI 不需要传 MCP 会话令牌。

## MCP 与本地参数

- get_current_status 无参。get_plan 传 plan_id，返回 plan 或 null。draft_plan 必传 plan_id、title，可传 dataset_ref、protocol_ref、thresholds、is_exploratory（布尔）、notes、derived_from。更新时先读再完整提交允许的字段，省略可选设置会恢复默认值，父关系创建后固定。不要回传 status、version、updated_at 或 null。
- upload_evidence 用 filename、visibility、content_base64，可附 evidence_id 和 sha256。只传符合权限和大小限制的内容。本地直接用 lab evidence register 文件名 --id 编号 --visibility public，公开级别仅用于明确允许的材料。大于 20 MiB 默认只登记摘要。检查 list_evidence 和 read_evidence_slice 的权限及实际返回。
- record_batch 必填 batch_id、plan_id、execution_status（running / finished / interrupted / failed_tech）、verification_status（pending_verify）、manifest_sha256（真实文件的完整 SHA-256）。传 config_version、dataset_ref、protocol_ref 和 summary 对象，含 evidence_uris。
- record_claim 必填 pool_id、comparison_id、metric_name、evidence_version、batch_id、value_text，可传 numeric_value、derived_from_claim_ids、base_ledger_seq。默认未核准。
- propose_gated_change 必填 topic_key、event_type、title、grant_scope、payload。同一事项沿用 topic_key。仅申请用户授权范围，检查返回状态和 list_pending_proposals，已有匹配回执时可能直接生效。禁止自行签发或代传凭据。
- 提案 payload 随类型变化。change_active_objective 需要 objective_summary 或 plan_summary。activate_dataset_or_protocol 需要 dataset_ref 或 protocol_ref。approve_experiment_plan 提供完整方案、版本、数据、协议及正式门槛。adjudicate_claim_status 提供 claim_id 与 new_status，受限引用附 boundary_note。人工审批由用户在独立审阅通道执行。
- review_roadmap、review_experiments、review_timeline、review_source 详见复盘技能。note_capture 和 note_pull 仅用于用户授权的笔记任务。面板入口仅在相应客户端使用。

- 批次 summary 顶层只放影响可比性的实验参数和已定义的专用字段，如 run_name、evidence_uris。准确率、正确数等结果放在 summary.results 内，科研按需登记 record_claim，工程按实际结果登记 record_claim。复现命令及完整输出放入单独的证据文件，真实影响结果的参数仍要单独列明。复盘会将未知顶层字段当成配置差异，不能为了排名隐藏真实差异。

## 讨论成果

先读 get_current_status.discussions。在已授权维护的项目中，用 save_discussion 或 lab save-discussion --input 文件名 暂存单行摘要。例如：

```json
{"topic_key":"dev-order","title":"开发优先级","summary":"建议先核对接口再迁移，减少返工。顺序待定，详见设计草稿。","source":"agent_proposal","confirmation":"pending"}
```

共同讨论用 joint_discussion，分歧用 discussing。提交完整字段，替换时带 expected_event_id（上次的 event_id），冲突先重读。同主题只展示最新版。读回核对。不得保存聊天全文、个人笔记、凭据、绝对路径或敏感信息。不要将讨论当成 draft_plan 或运行依据。仅 human_approver 通道可对原版本原文提交 confirmed 或 declined，已处理主题不可覆写。确认只记录用户态度，执行和正式审批另行处理。

## personal-dev 工程验证

在 run_manifest.json 或 record_batch 的 summary 中可填 `{"validation_scope":["automated","simulated","real_client"],"validation_note":"真实客户端运行，模型服务为模拟，未测生产环境"}`。标签可多选，建议 automated、simulated、real_client、real_device、production、manual。仅选择实际覆盖项，缺失显示未标注。不能把标签当作核准。清单首次入账前填妥，重复同一批次、状态和摘要不会补写元数据。

每次实际测试都须登记批次及可核实结果。reconcile 只代办批次与工件，仍需 record_claim。pool_id 对应验证对象，comparison_id 对应配置，metric_name 对应检查项，value_text 填实测结果，evidence_version 指向本次证据。validation_note 不代替核准 citable_restricted 所需的 boundary_note。save_discussion 仅接续方案讨论和共识。

## 新运行的时间线分组

先用 `lab --root ./my-study call record_batch --schema` 查看 `summary` 是否支持 `timeline_group`。工程按开发目标建任务，构建、回归、实机各用一组。科研按研究问题建任务，组对应实验设计。不同随机种子、重复实验和重试各用独立的 `batch_id`，保留各自配置、状态、版本和证据。

新运行登记前必须先查 list_timeline_groups(plan_id)。同数据和协议下优先在 summary.timeline_group 复用 task_id 和 group_id。新建只给标题，由服务端分配 ID。每次运行单独登记。同批次同清单更新状态、归属不明或旧服务不支持时省略标签。不得代替用户确认合并。 请先核对工具能力。查询默认最近 10 组，has_more 时可增至 50。新增验证组用 task_id 和 group_title。新任务用 task_title 和 group_title。标题限 1 至 160 个可公开字符，禁用路径和密钥。遇到 timeline_group_conflict 先核查原归属。possible_duplicates 仅供用户核对。

## 交接摘要

仅在复盘扩展支持时传 `{"handoff":true}`，可选 task_id、plan_id、at_seq。与 grouped、history_preview、navigation 分开调用。先查全部任务，留意 ungrouped 和 archive_unassigned_alerts，再按计划和任务精确筛选。相同任务 ID 的数据与协议版本仍单列。attention 各项可重叠，不能相加当作失败次数。每类最多三个入口，按原序号调 review_timeline 或用 review_source 查证。
