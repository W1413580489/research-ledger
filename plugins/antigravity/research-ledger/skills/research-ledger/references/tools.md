# 调用方式与必要字段

以当前工具 schema 和 CLI --help 为准。

## 本地 CLI

使用配套 CLI。先核对档案身份，再替换占位符。以下各命令按需使用。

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

lab call --help 列工具，--schema 只看定义。--input 接 UTF-8 JSON 文件或 -（标准输入），无参可省。draft-plan、record-batch、record-claim 等价于 call 加对应下划线工具名。CLI 无需 MCP 令牌。检查退出码并读回。

## MCP 与本地参数

- 接续用 brief 可省略同类已结束批次的较早编号，讨论见 discussions。compact 保留编号，默认 full 保留原顺序。旧服务按其 schema 选择。
- 异质历史用 get_current_status(view="window") 按新到旧分页，可传 plan_id。batch_page.global_attention 为全局需关注数，去掉计划筛选并传 attention_only=true 回查未结束、异常、校验问题与漂移。待校验数另列。工程任务总览见 full。
- list_evidence(view="summary") 按证据 ID 升序返回可见项、完整哈希与可用性，单件详情用 list_evidence(evidence_id="实际编号")。两种分页均默认 10 条，limit 取 1–100，offset 从 0 开始，按 batch_page 或 page 的 next_offset 续读，null 结束。跨页 ledger_seq 改变时重新读取。
- 本地公开清单可用 lab reconcile --readback 批次ID（可重复），仅处理 evidence/runs/同名批次/run_manifest.json，须带全局 --expect-project。按实际文件生成摘要和链接，清单不指定 manifest_sha256 或 evidence_uris，核验状态仅 pending_verify。读回执行、校验、漂移及逐件编号、哈希、可用性，核对源文件和已托管副本。只覆盖指定批次，不含结论、全局冲突和其他清单。不用于远端或 --summary。失败可能已部分写入，先检查再重试。
- lab reconcile --summary 只精简回执，每类最多列 3 个编号。抽样不能代替完整核对，按需查证据与批次，重复对账不会重放上次回执。
- 更新方案先读 get_plan，再完整提交允许的字段。省略可选设置会恢复默认值，派生关系创建后固定。不要回传服务端状态、版本、时间戳或 null。
- 仅上传获授权的证据。公开可见须明确允许。大于 20 MiB 的本地文件默认只登记摘要，核对实际可读范围。
- 批次指纹取真实清单，Agent 仅报 pending_verify。结论默认未核准。
- 同一提案沿用 topic_key，限用户授权范围。已有匹配回执时可能直接生效，检查实际返回。禁止自行签发或代传凭据。
- 提案 payload 随类型变化。change_active_objective 需要 objective_summary 或 plan_summary。activate_dataset_or_protocol 需要 dataset_ref 或 protocol_ref。approve_experiment_plan 提供完整方案、版本、数据、协议及正式门槛。adjudicate_claim_status 提供 claim_id 与 new_status，受限引用附 boundary_note。人工审批由用户在独立审阅通道执行。
- review_roadmap、review_experiments、review_timeline、review_source 详见复盘技能。note_capture 和 note_pull 仅用于用户授权的笔记任务。面板入口仅在相应客户端使用。

- 批次 summary 顶层只放影响可比性的实验参数和已定义的专用字段，如 run_name、evidence_uris。准确率、正确数等结果放在 summary.results 内，需要单独追踪或正式引用的重要结果用 record_claim。复现命令及完整输出放入单独的证据文件，真实影响结果的参数仍要单独列明。复盘会将未知顶层字段当成配置差异，不能为了排名隐藏真实差异。

## 讨论成果

先读 get_current_status.discussions。在已授权维护的项目中，用 save_discussion 或 lab save-discussion --input 文件名 暂存单行摘要。例如：

```json
{"topic_key":"dev-order","title":"开发优先级","summary":"建议先核对接口再迁移，减少返工。顺序待定，详见设计草稿。","source":"agent_proposal","confirmation":"pending"}
```

共同讨论用 joint_discussion，分歧用 discussing。更新传完整字段和最新 expected_event_id，冲突重读。禁存聊天全文、个人笔记、凭据、绝对路径和敏感信息。仅 human_approver 可对原文确认或否决，已处理不可改，确认不授权执行。

## 可选离线检查

在已核对的 CLI 目标参数后加 `lint --plan-id demo --dataset-ref d1 --protocol-ref p1 --metric-name accuracy`。只读比对声明值，方案优先，缺省回查现行版本。指标仅比对方案 thresholds 的键，不传时不适用。退出码 0 表示已检查字段匹配，2 为存在不一致，3 为信息不足（含方案不存在）。探索偏离可记录说明后按原授权入账。检查不核实实际运行、不核准方案或引用，也不替代人工审批。

运行进程可用 research_ledger.runtime_audit.save_observation 保存最终参数指纹，再用 `lint --run-dir 批次目录`。自定义路径用 --manifest 和 --observed。只核对已采集字段，对账快照不能替代运行观测。覆盖与证据版本提示需结合探索目的判断。

## personal-dev 工程验证

在 run_manifest.json 或 record_batch 的 summary 中可填 `{"validation_scope":["automated","simulated","real_client"],"validation_note":"真实客户端运行，模型服务为模拟，未测生产环境"}`。标签可多选，建议 automated、simulated、real_client、real_device、production、manual。仅选择实际覆盖项，缺失显示未标注。不能把标签当作核准。清单首次入账前填妥，重复同一批次、状态和摘要不会补写元数据。

reconcile 登记批次和工件，关键结论另用 record_claim。工程验证对象对应 pool_id，配置对应 comparison_id，检查项对应 metric_name。validation_note 不能代替受限引用的 boundary_note。

## 新运行的时间线分组

工程按开发目标建任务，构建、回归、实机各用一组。科研按研究问题建任务，组对应实验设计。不同随机种子、重复实验和重试各用独立的 `batch_id`，保留各自配置、状态、版本和证据。

用 get_plan(include_groups=true) 返回的 timeline_groups，或 list_timeline_groups(plan_id)。切换档案、权限、计划、seq 或状态未知须重查。has_more 时可把 limit 从 10 增至 50。同数据与协议复用 task_id + group_id；新组传 task_id + group_title，新任务传 task_title + group_title。标题限 1 至 160 个公开字符，禁止路径或密钥。仅更新状态、归属不明或服务不支持时省略标签。冲突查原归属，possible_duplicates 仅供用户核对。

## 交接摘要

仅在复盘扩展支持时传 `{"handoff":true}`，可选 task_id、plan_id、at_seq。与 grouped、history_preview、navigation 分开调用。按需筛选，留意未归组运行与档案提醒。相同任务 ID 的数据与协议版本仍单列。attention 各项可重叠，不能相加当作失败次数。每类最多三个入口，按原序号调 review_timeline 或用 review_source 查证。
