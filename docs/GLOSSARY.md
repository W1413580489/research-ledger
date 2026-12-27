# Vocabulary & State Glossary / 权威状态与术语双语对照表

> 词典结构版本 / Vocabulary schema `2.1.0` · `lab glossary` · `vocab.json`

运行结束、工件校验通过与结论可引用分别判断。 / Track execution, verification and citability separately.

| 判断 / Question | 字段 / Field | 示例 / Example |
| --- | --- | --- |
| 是否运行结束？ / Did the run finish? | `execution_status` | `finished` |
| 是否已核验？ / Are artifacts verified? | `verification_status` | `pending_verify` → `verified` |
| 能否正式引用？ / Can I cite the claim? | `claim_status` | `unapproved` → `citable` / `citable_restricted` |

箭头仅示意可能的变化。受限引用须附限制说明。 / Changes require review. Include the boundary note for restricted citations.

## 状态与枚举 / Machine enums

按字段选择合法值，写入仍受角色和审批限制。 / Allowed values depend on the field, role and approval.

### `authority_mode`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `git_main_authority` | 本地 Git 主干权威 | Git Main Branch Authority |
| `mcp_server_authority` | 中心 MCP 服务端权威 | Central MCP Server Authority |

### `doc_write_rule`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `generated_readonly` | 自动生成（只读） | Generated (Read-Only) |
| `working_writable` | 自由编辑 | Working (Writable) |
| `append_only` | 只追加留痕 | Append-Only |

### `gated_event_type`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `change_active_objective` | 变更现行研究计划或主线 | Change Active Plan / Objective |
| `activate_dataset_or_protocol` | 冻结或切换正式数据集/口径 | Freeze / Switch Dataset or Protocol |
| `approve_experiment_plan` | 正式实验方案定稿/改版/批复预算 | Approve / Freeze Experiment Plan |
| `adjudicate_claim_status` | 裁决、降级或撤销可引用结论 | Adjudicate Claim Citability Status |

### `plan_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `draft` | 草稿 | Draft |
| `frozen` | 已定稿 | Frozen |
| `running` | 运行中 | Running |
| `closed` | 已结案 | Closed |
| `superseded` | 已替代 | Superseded |
| `abandoned` | 已放弃 | Abandoned |

### `execution_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `running` | 运行中 | Running |
| `interrupted` | 中断待续 | Interrupted |
| `finished` | 运行结束 | Finished |
| `failed_tech` | 运行异常 | Execution Failed |

### `verification_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `pending_verify` | 待校验 | Pending Verification |
| `verified` | 校验通过 | Verified |
| `verify_failed` | 校验异常 | Verification Failed |

### `claim_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `unapproved` | 未核准 | Unapproved |
| `citable` | 可引用（正式口径） | Citable (Primary) |
| `citable_restricted` | 受限可引用 | Citable (Restricted) |
| `citation_hold` | 暂缓引用 | Citation Hold |
| `superseded` | 已替代 | Superseded |
| `revoked` | 已撤销 | Revoked |

### `failure_kind`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `tech_failure` | 技术/工程失败 | Technical / Engineering Failure |
| `below_threshold_pending_review` | 低于预登记门槛（待复盘归因） | Below Pre-Registered Threshold (Pending Review) |
| `scientific_negative` | 复盘确认的负面发现 | Confirmed Negative Finding |
| `validity_downgrade` | 事后效度降级 | Post-Hoc Validity Downgrade |
| `abandoned_route` | 被放弃的路线 | Abandoned Approach |

### `failure_attribution`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `uninvestigated` | 待查 | Uninvestigated |
| `root_caused` | 已定位 | Root-Caused |
| `mitigated` | 已修补 | Mitigated |
| `accepted_limitation` | 固有边界 | Accepted Limitation |

### `evidence_visibility`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `public` | 普通公开 | Public |
| `holdout_isolated` | 留出隔离 | Holdout Isolated |
| `blind_restricted` | 盲核专用 | Blind-Review Restricted |

### `evidence_availability`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `hosted_available` | 已托管可用 | Hosted & Available |
| `local_only` | 仅在源机本地 | Local Only (Source Host) |

### `proposal_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `pending` | 待审 | Pending |
| `approved` | 已批准 | Approved |
| `deferred` | 已暂缓 | Deferred |
| `dismissed` | 已丢弃（仅为讨论） | Dismissed (Discussion Only) |
| `withdrawn` | 已撤回 | Withdrawn |

### `conflict_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `open` | 待裁决冲突 | Open Conflict |
| `resolved` | 已裁决 | Resolved |

### `decision_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `active` | 现行生效 | Active |
| `superseded` | 已被替代 | Superseded |
| `revoked` | 已撤销 | Revoked |

## 档案、工作流与复盘术语 / Archive, workflow and review terms

以下是界面、字段与工具的说明。请勿作为状态枚举提交。 / These labels describe fields, controls and tools. Do not submit them as status values.

### `timeline_handoff`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `handoff` | 交接摘要 | Handoff | 只读摘要，不能替代审批或结论。 |
| `tasks` | 任务 | Tasks | 按计划、数据和协议拆分。 |
| `ungrouped` | 未归组运行 | Ungrouped runs | 未能确定任务的独立批次。 |
| `unassigned` | 未归属提醒 | Unassigned alerts | 没有对应批次的待查记录或冲突。 |
| `evidence` | 可见证据 | Visible evidence | 仅列当前角色在截止序号可见的已登记证据。 |
| `exceptions` | 曾异常 | Past or current issues | 曾中断、技术失败或核验异常的独立运行，包括后来恢复的运行。 |
| `current_exceptions` | 当前异常 | Current exceptions | 以每批次最后一次状态为准。 |
| `pending_verify` | 工件待校验 | Artifacts pending verification | 只统计待校验运行，不表示有审批请求。 / Run count, independent of approval requests. |
| `running` | 运行中 | Running | 截至指定序号仍在运行。 |
| `open_failures` | 待查或已定位未修补 | Failures awaiting investigation or mitigation | 待查和已定位的失败记录数，不等于异常批次数。 |
| `open_conflicts` | 未解决冲突 | Open conflicts | 通过批次或结论确定归属的未解决冲突。 |
| `unapproved` | 未核准结论 | Unapproved claims | 不授权引用。 |
| `citation_hold` | 暂缓引用 | Citation on hold | 包括受上游冲突影响的结论。 |
| `revoked` | 已撤销结论 | Revoked claims | 不得继续引用。 |
| `citable_restricted` | 受限引用 | Restricted citation | 查阅原始限制后再使用。 |

### `timeline_history`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `history_preview` | 历史整理预览 | History preview | 只读候选，须由用户核对实际任务归属。 |
| `rename_task` | 任务改名 | Task renamed | 保留任务标识和历史标题。 |
| `rename_group` | 验证组改名 | Group renamed | 保留验证组标识和历史标题。 |
| `merge` | 合并验证组 | Groups merged | 仅改变导航归属，每次运行仍独立。 |
| `timeline_linked` | 历史关联 | History linked | 仅改变分组导航，保留原批次和证据。 |
| `timeline_unlinked` | 撤销历史关联 | History unlinked | 解除指定关联，保留原事件及操作历史。 |
| `same_recorded_scope` | 计划及已记录的版本字段一致 | Matching plan and recorded versions | 缺失值不证明版本一致。 |
| `partial_link` | 关联后出现其他记录 | Additional events outside link | 请复核原关联。 |
| `invalid_summary` | 摘要格式异常 | Invalid summary | 保留原记录。 |
| `conflicting_tags` | 标签不全或冲突 | Incomplete or conflicting tags | 不覆盖原标签。 |
| `invalid_scope` | 归属信息无效 | Invalid scope | 缺少有效计划或版本字段无效。 |
| `conflicting_history` | 批次版本或清单冲突 | Conflicting versions or manifests | 保留各次状态记录。 |
| `single_run` | 没有同范围的其他运行 | No matching peer | 仅有一次运行。 |

### `timeline_view`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `tasks` | 项目历程 | Tasks | 按任务最近一次活动定位。无法明确归组的事件独立展示。 |
| `groups` | 实验与验收 | Groups | 按实验或验证组查看，统计包含组内全部运行。 |
| `all` | 全部记录 | All events | 按序号列出原时间线的每条记录，不包含非时间线事件。 |

### `timeline_group`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `task_id` | 任务标识 | Task ID | 同一档案、计划、数据与协议范围内的任务标识，不代表审批。 |
| `group_id` | 实验或验证组标识 | Experiment or validation group ID | 只在任务内归组。每次独立运行保留自己的批次和证据。 |
| `exception_runs` | 曾出现异常的运行数 | Runs with recorded exceptions | 截至所选序号曾失败、中断或校验异常的独立运行数，包含后来恢复的运行。 |

### `archive_identity`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `project_uuid` | 研究档案身份证号 | Archive UUID | 项目名可重复。写入前核对该档案的唯一标识。 |
| `ledger_id` | 绑定档案标识 | Bound ledger ID | 新档案应与 project_uuid 一致。读取失败时暂停访问。 |
| `window` | 面板内部隔离 | Internal panel isolation | 保留旧客户端兼容，界面不再提供该选项。 |
| `session` | 仅当前会话 | This session | 依赖宿主传递可识别的会话标识。 |
| `workspace` | 绑定工作区 | Workspace binding | 用户确认后，可由新会话接续同一档案。 |
| `binding_resume` | 接续已确认档案 | Resume approved binding | 查找工作区锚点或已确认的绑定。不会自动新建项目。 |
| `LEDGER_UNBOUND` | 尚未绑定 | No archive bound | 用户可通过面板选择档案。不可猜测目标。 |

### `workflow_reference`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `plan_id` | 实验方案编号 | Plan ID | 标识实验设计。定稿后修改须另建方案。 |
| `derived_from` | 父方案 | Parent plan | 明确的方案派生关系，不表示子方案已获批。 |
| `batch_id` | 实验批次编号 | Batch ID | 标识一次执行，关联 plan_id。 |
| `manifest_sha256` | 运行清单摘要 | Run manifest SHA-256 | 以运行清单的实际字节计算，不能代替独立核验。 |
| `evidence_uris` | 证据引用列表 | Evidence URIs | 批次通过 summary.evidence_uris 关联 ev:// 证据。 |
| `evidence_version` | 证据版本 | Evidence version | 标明指标计算所用的证据版本。 |
| `claim_id` | 指标结论编号 | Claim ID | 每项结论有独立的引用资格。 |
| `topic_key` | 提案议题键 | Proposal topic key | 同一事项复用该键，避免产生重复待审卡。 |
| `grant_scope` | 授权范围 | Grant scope | 审批只适用于获批内容与范围。 |
| `ledger_seq` | 台账序号 | Ledger sequence | 本档案事件的权威顺序，不等于里程碑总数。 |
| `selected_seq` | 回放序号 | Replay position | 默认选择最近里程碑，可能早于最新台账序号。 |
| `ranking_allowed` | 允许排名 | Ranking allowed | 为 false 时不能据此排名。排名与正式引用分别判断。 |

### `review_baseline_item`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `in_use` | 当前使用 | In Use | 该项与 08 对应现行指针一致。 |
| `historical` | 历史版本 | Historical Version | 该项与已知现行指针不同，不表示原决策撤销。 |
| `unconfirmed` | 无法确认 | Unconfirmed | 缺少可核对的现行指针或记录。 |

### `review_baseline_usage`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `current_baseline` | 当前基线 | Current Baseline | 数据集和协议均记录且均为当前使用。 |
| `current_dataset` | 当前数据集 | Current Dataset | 该节点只记录数据集且与现行指针一致。 |
| `current_protocol` | 当前协议 | Current Protocol | 该节点只记录协议且与现行指针一致。 |
| `partial_dataset_only` | 数据集当前使用 | Dataset in Use | 双项中仅数据集确认在用，协议状态另列。 |
| `partial_protocol_only` | 协议当前使用 | Protocol in Use | 双项中仅协议确认在用，数据集状态另列。 |
| `historical_version` | 历史版本 | Historical Version | 所记录的各项均确认是历史版本。 |
| `unconfirmed` | 无法确认 | Unconfirmed | 无法确定整体使用情况，保留分项依据。 |

### `review_node`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `root_objective` | 初始研究目标 | Initial Research Objective | 项目初始化时的目标。 |
| `objective_shift` | 研究目标变更 | Research Objective Change | 目标变更事件，不自动推断原因。 |
| `dataset_protocol_freeze` | 数据集或协议冻结 | Dataset or Protocol Freeze | 冻结或切换记录，现行性另查 08。 |
| `plan_branch` | 实验方案 | Experiment Plan | 由 plan_id 标识，不代表必然是分支。 |

### `review_relation`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `derived_from` | 衍生自 | Derived From | 以明确登记的父方案为准。 |
| `supersedes` | 替代 | Supersedes | 以明确的替代引用为准。 |
| `approved_plan` | 定稿方案 | Approved Plan | 定稿时的目标背景，不代表衍生。 |
| `baseline_freeze` | 基线冻结 | Baseline Freeze | 冻结时的目标背景，不代表衍生。 |
| `objective_shift` | 目标变更 | Objective Change | 目标事件的演进顺序，不代表因果。 |

### `review_value_source`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `batch` | 批次记录 | Batch Record | 来自批次本身，不能据此推断已校验。 |
| `plan` | 方案记录 | Plan Record | 只有设计依据，不确认实际执行值。 |
| `missing` | 未记录 | Not Recorded | 对应来源未提供，不表示数值为零。 |

### `review_citation_summary`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `no_claims` | 无已登记结论 | No Registered Claims | 批次无已登记结论，不等于未核准。 |
| `mixed_with_hold` | 混合（含可引用与暂缓引用） | Mixed (Citable and on Hold) | 保留各结论状态，包括受限可引用的限制。 |
| `mixed` | 多种引用状态 | Multiple Citation Statuses | 其他多状态组合，展开逐条查看。 |

### `review_display`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `unlinked` | 未关联 | Unlinked | 缺少明确关联，不推断原因。 |
| `unknown_time` | 时间未知 | Unknown Time | 没有可用的时间定位。 |
| `cannot_reconstruct` | 无法还原 | Cannot Reconstruct | 缺少当时的历史版本或证据。 |
| `not_computed` | 不计算 | Not Computed | 未生成差值，不能解释为零或方法无效。 |

### `review_milestone`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `batch_recorded` | 实验批次记录 | Batch Recorded | 展示当次执行和校验状态。 |
| `failure_recorded` | 失败记录 | Failure Recorded | 以实际失败类型展示，不自动推断原因。 |
| `history_backfill` | 历史补录 | History Backfill | 补录背景，不改变现行研究主线。 |
| `project_initialized` | 项目立项初始化 | Project Initialized | 项目起点。 |
| `plan_abandoned` | 放弃实验方案 | Plan Abandoned | 已有放弃事件。 |
| `conflict_opened` | 发现作用域冲突 | Conflict Opened | 已有冲突登记。 |
| `conflict_resolved` | 争议冲突已裁决 | Conflict Resolved | 已有冲突裁决记录。 |
| `authority_migrated` | 权威模式迁移 | Authority Migrated | 账本权威来源变更。 |

### `review_change`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `claim_downgrade` | 结论降级或替代 | Claim Downgrade or Replacement | 须同时给出具体结论状态。 |
| `claim_revision` | 结论裁决更新 | Claim Adjudication Update | 已有结论裁决变更。 |
| `conflict_downgrade` | 后续冲突触发暂缓引用 | Citation Hold Following Conflict | 仅指受影响的结论。 |
| `conflict_resolved` | 后续冲突已裁决 | Later Conflict Resolution | 不推断自动恢复引用。 |
| `plan_abandoned` | 后续放弃方案 | Later Plan Abandonment | 关联方案后续被放弃。 |
| `plan_superseded` | 后续替代方案 | Later Plan Replacement | 关联方案后续被替代。 |
| `decision_superseded` | 后续替代决策 | Later Decision Replacement | 关联决策后续被替代。 |
| `objective_revised` | 后续变更研究目标 | Later Objective Change | 当前节点之后的目标变更。 |
| `baseline_revised` | 后续变更基线 | Later Baseline Change | 当前节点之后的数据集或协议变更。 |
| `evidence_superseded` | 后续替代证据 | Later Evidence Replacement | 证据出现替代记录，不自动裁决结论。 |
| `later_failure_recorded` | 后续登记失败记录 | Later Failure Record | 具体类别及归因沿用核心字典。 |

### `validation_scope`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `automated` | 自动化 | Automated | personal-dev · 验证范围可选标签，可多选。 |
| `simulated` | 模拟环境 | Simulated | personal-dev · 验证范围可选标签，可多选。 |
| `real_client` | 真实客户端 | Real client | personal-dev · 验证范围可选标签，可多选。 |
| `real_device` | 实机 | Real device | personal-dev · 验证范围可选标签，可多选。 |
| `production` | 生产环境 | Production | personal-dev · 验证范围可选标签，可多选。 |
| `manual` | 人工验证 | Manual | personal-dev · 验证范围可选标签，可多选。 |

### `engineering_claim`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `citable` | 已核准 | Approved | personal-dev · 工程展示用语。 |
| `citable_restricted` | 限定范围内有效 | Approved within scope | personal-dev · 工程展示用语。 |
| `citation_hold` | 暂缓采用 | On hold | personal-dev · 工程展示用语。 |

### `engineering_decision`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `change_active_objective` | 调整项目目标 | Change project objective | personal-dev · 工程展示用语。 |
| `activate_dataset_or_protocol` | 启用测试基线或验收规范 | Activate test baseline or acceptance criteria | personal-dev · 工程展示用语。 |
| `approve_experiment_plan` | 核准迭代方案 | Approve iteration plan | personal-dev · 工程展示用语。 |
| `adjudicate_claim_status` | 核定验证结论 | Review validation finding | personal-dev · 工程展示用语。 |

### `engineering_fields`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `validation_scope` | 验证范围 | Validation scope | personal-dev · summary.validation_scope 可多选，不代表核准或发布许可。 |
| `validation_note` | 验证说明与未验证事项 | Validation notes and limitations | 说明已测与未测范围，不代替 boundary_note。 |
| `unspecified` | 未标注 | Unspecified | 历史缺失时展示，不推断验证范围。 |
| `pool_id` | 验证对象 | Validation target | personal-dev · 工程展示用语。 |
| `comparison_id` | 测试配置 | Test configuration | personal-dev · 工程展示用语。 |
| `metric_name` | 检查项 | Check | personal-dev · 工程展示用语。 |
| `batch_id` | 测试批次 | Test run | personal-dev · 工程展示用语。 |
| `plan_id` | 迭代方案 | Iteration plan | personal-dev · 工程展示用语。 |
| `verification_status` | 工件校验 | Artifact verification | personal-dev · 工程展示用语。 |
| `boundary_note` | 适用范围与未验证事项 | Scope and limitations | personal-dev · 工程展示用语。 |
| `record_batch` | 登记测试批次 | Record test run | personal-dev · 工程展示用语。 |
| `record_claim` | 登记验证结论 | Record validation finding | personal-dev · 工程展示用语。 |
| `save_discussion` | 接续方案与共识 | Continue discussion | 不代替测试批次和证据。 |

### `progress_view`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `brief` | 轻量视图 | Brief view | 同类已结束批次仅列最近编号，讨论见 discussions。 / Latest ID per eligible group. Discussions appear separately. |
| `compact` | 紧凑视图 | Compact view | 可合并重复行，保留所有编号。 / Groups repeated rows and keeps all IDs. |
| `full` | 完整视图 | Full view | 默认按原顺序列出批次。 / Default view in original order. |

### `managed_install`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `core` | 核心模式 | Core mode | 托管新装默认。 / Default for new managed installs. |
| `full` | 完整模式 | Full mode | 核心、现场笔记和研究复盘。 / Core, Field Notes and Research Review. |

### `engineering_progress`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `overview` | 工程进度 | Engineering progress | 运行结束不代表任务完成。 / Finished runs do not establish acceptance. |
| `latest` | 各任务最近一次运行 | Latest run by task | 按已有任务分组。 / Uses recorded task groups. |
| `decisions` | 需要人工决定 | Human decisions | 待审提案和未决冲突。 / Pending proposals and open conflicts. |

### `runtime_checks`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `observation` | 运行时观测 | Runtime observation | 记录实际参数。 / Captures effective parameters. |
| `audit` | 运行时核查 | Runtime audit | 仅核对可观测字段。 / Checks observable fields only. |
| `configuration_drift` | 配置偏离 | Configuration drift | 实际配置与声明不一致。 / Observed settings differ from declarations. |
| `evidence_drift` | 证据变化 | Evidence drift | 登记后证据内容变化。 / Content changed after registration. |
