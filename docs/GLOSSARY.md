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
