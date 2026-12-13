# Vocabulary & State Glossary / 权威状态与术语双语对照表

> Auto-generated from `vocab.json` (version `2.1.0`). All machine schemas strictly validate the `Machine Enum` column; human views render `ZH` or `EN`.

## `authority_mode`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `git_main_authority` | 本地 Git 主干权威 | Git Main Branch Authority |
| `mcp_server_authority` | 中心 MCP 服务端权威 | Central MCP Server Authority |

## `doc_write_rule`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `generated_readonly` | 自动生成（只读） | Generated (Read-Only) |
| `working_writable` | 自由编辑 | Working (Writable) |
| `append_only` | 只追加留痕 | Append-Only |

## `gated_event_type`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `change_active_objective` | 变更现行研究计划或主线 | Change Active Plan / Objective |
| `activate_dataset_or_protocol` | 冻结或切换正式数据集/口径 | Freeze / Switch Dataset or Protocol |
| `approve_experiment_plan` | 正式实验方案定稿/改版/批复预算 | Approve / Freeze Experiment Plan |
| `adjudicate_claim_status` | 裁决、降级或撤销可引用结论 | Adjudicate Claim Citability Status |

## `plan_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `draft` | 草稿 | Draft |
| `frozen` | 已定稿 | Frozen |
| `running` | 运行中 | Running |
| `closed` | 已结案 | Closed |
| `superseded` | 已替代 | Superseded |
| `abandoned` | 已放弃 | Abandoned |

## `execution_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `running` | 运行中 | Running |
| `interrupted` | 中断待续 | Interrupted |
| `finished` | 运行结束 | Finished |
| `failed_tech` | 运行异常 | Execution Failed |

## `verification_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `pending_verify` | 待校验 | Pending Verification |
| `verified` | 校验通过 | Verified |
| `verify_failed` | 校验异常 | Verification Failed |

## `claim_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `unapproved` | 未核准 | Unapproved |
| `citable` | 可引用（正式口径） | Citable (Primary) |
| `citable_restricted` | 受限可引用 | Citable (Restricted) |
| `citation_hold` | 暂缓引用 | Citation Hold |
| `superseded` | 已替代 | Superseded |
| `revoked` | 已撤销 | Revoked |

## `failure_kind`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `tech_failure` | 技术/工程失败 | Technical / Engineering Failure |
| `below_threshold_pending_review` | 低于预登记门槛（待复盘归因） | Below Pre-Registered Threshold (Pending Review) |
| `scientific_negative` | 复盘确认的负面发现 | Confirmed Negative Finding |
| `validity_downgrade` | 事后效度降级 | Post-Hoc Validity Downgrade |
| `abandoned_route` | 被放弃的路线 | Abandoned Approach |

## `failure_attribution`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `uninvestigated` | 待查 | Uninvestigated |
| `root_caused` | 已定位 | Root-Caused |
| `mitigated` | 已修补 | Mitigated |
| `accepted_limitation` | 固有边界 | Accepted Limitation |

## `evidence_visibility`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `public` | 普通公开 | Public |
| `holdout_isolated` | 留出隔离 | Holdout Isolated |
| `blind_restricted` | 盲核专用 | Blind-Review Restricted |

## `evidence_availability`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `hosted_available` | 已托管可用 | Hosted & Available |
| `local_only` | 仅在源机本地 | Local Only (Source Host) |

## `proposal_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `pending` | 待审 | Pending |
| `approved` | 已批准 | Approved |
| `deferred` | 已暂缓 | Deferred |
| `dismissed` | 已丢弃（仅为讨论） | Dismissed (Discussion Only) |
| `withdrawn` | 已撤回 | Withdrawn |

## `conflict_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `open` | 待裁决冲突 | Open Conflict |
| `resolved` | 已裁决 | Resolved |

## `decision_status`

| Machine Enum | 中文展示 (ZH) | English Display (EN) |
| --- | --- | --- |
| `active` | 现行生效 | Active |
| `superseded` | 已被替代 | Superseded |
| `revoked` | 已撤销 | Revoked |

# 复盘只读展示词条 / Read-only Review Terms

仅用于显示，不是可写入账本的状态或事件。 / Display only. Never use as ledger states or events.

## `review_baseline_item`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `in_use` | 当前使用 | In Use | 该项与 08 对应现行指针一致。 |
| `historical` | 历史版本 | Historical Version | 该项与已知现行指针不同，不表示原决策撤销。 |
| `unconfirmed` | 无法确认 | Unconfirmed | 缺少可核对的现行指针或记录。 |

## `review_baseline_usage`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `current_baseline` | 当前基线 | Current Baseline | 数据集和协议均记录且均为当前使用。 |
| `current_dataset` | 当前数据集 | Current Dataset | 该节点只记录数据集且与现行指针一致。 |
| `current_protocol` | 当前协议 | Current Protocol | 该节点只记录协议且与现行指针一致。 |
| `partial_dataset_only` | 数据集当前使用 | Dataset in Use | 双项中仅数据集确认在用，协议状态另列。 |
| `partial_protocol_only` | 协议当前使用 | Protocol in Use | 双项中仅协议确认在用，数据集状态另列。 |
| `historical_version` | 历史版本 | Historical Version | 所记录的各项均确认是历史版本。 |
| `unconfirmed` | 无法确认 | Unconfirmed | 无法确定整体使用情况，保留分项依据。 |

## `review_node`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `root_objective` | 初始研究目标 | Initial Research Objective | 项目初始化时的目标。 |
| `objective_shift` | 研究目标变更 | Research Objective Change | 目标变更事件，不自动推断原因。 |
| `dataset_protocol_freeze` | 数据集或协议冻结 | Dataset or Protocol Freeze | 冻结或切换记录，现行性另查 08。 |
| `plan_branch` | 实验方案 | Experiment Plan | 由 plan_id 标识，不代表必然是分支。 |

## `review_relation`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `derived_from` | 衍生自 | Derived From | 以明确登记的父方案为准。 |
| `supersedes` | 替代 | Supersedes | 以明确的替代引用为准。 |
| `approved_plan` | 定稿方案 | Approved Plan | 定稿时的目标背景，不代表衍生。 |
| `baseline_freeze` | 基线冻结 | Baseline Freeze | 冻结时的目标背景，不代表衍生。 |
| `objective_shift` | 目标变更 | Objective Change | 目标事件的演进顺序，不代表因果。 |

## `review_value_source`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `batch` | 批次记录 | Batch Record | 来自批次本身，不能据此推断已校验。 |
| `plan` | 方案记录 | Plan Record | 只有设计依据，不确认实际执行值。 |
| `missing` | 未记录 | Not Recorded | 对应来源未提供，不表示数值为零。 |

## `review_citation_summary`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `no_claims` | 无已登记结论 | No Registered Claims | 批次无已登记结论，不等于未核准。 |
| `mixed_with_hold` | 混合（含可引用与暂缓引用） | Mixed (Citable and on Hold) | 保留各结论状态，包括受限可引用的限制。 |
| `mixed` | 多种引用状态 | Multiple Citation Statuses | 其他多状态组合，展开逐条查看。 |

## `review_display`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `unlinked` | 未关联 | Unlinked | 缺少明确关联，不推断原因。 |
| `unknown_time` | 时间未知 | Unknown Time | 没有可用的时间定位。 |
| `cannot_reconstruct` | 无法还原 | Cannot Reconstruct | 缺少当时的历史版本或证据。 |
| `not_computed` | 不计算 | Not Computed | 未生成差值，不能解释为零或方法无效。 |

## `review_milestone`

| Display Key | 中文 | English | 适用范围 |
| --- | --- | --- | --- |
| `project_initialized` | 项目立项初始化 | Project Initialized | 项目起点。 |
| `plan_abandoned` | 放弃实验方案 | Plan Abandoned | 已有放弃事件。 |
| `conflict_opened` | 发现作用域冲突 | Conflict Opened | 已有冲突登记。 |
| `conflict_resolved` | 争议冲突已裁决 | Conflict Resolved | 已有冲突裁决记录。 |
| `authority_migrated` | 权威模式迁移 | Authority Migrated | 账本权威来源变更。 |

## `review_change`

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
