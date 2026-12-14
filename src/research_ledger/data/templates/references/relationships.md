# 关联与解释

- 项目名可重复。project_uuid 唯一标识档案，ledger_seq 是本档案的事件序号。笔记、待审卡和筛选后的里程碑数量不等于 seq。
- 目标与方案分开。draft_plan 创建或整份更新实验设计。方案被正式批准，或其 derived_from 链能追溯至已批准方案，才进入路线图。派生不等于子方案获批。独立草稿出现在 unlinked.plans，仍能记录和查看批次。不要为了显示而虚构关联。
- 新建派生方案时使用新 plan_id 和已有父方案 ID。定稿提案须保留真实父关系。supersedes_plan_id 表示替代旧方案，会改变旧方案状态，只有明确替代才使用。
- 一份方案可有多次运行。batch_id 标识一次执行，plan_id 连接方案，summary.evidence_uris 连接实际证据。重跑用新 ID，中断后同一次执行续报需保留上下文和新清单摘要。
- 结论由 pool_id、comparison_id、metric_name、evidence_version、batch_id 定位。证据版本真实一致时才填相同值。derived_from_claim_ids 只登记真实计算依赖。发生值冲突时保留原始记录，走人工裁决。
- 运行状态、证据校验、引用状态分别报告。引用条件见主说明。笔记不会自动成为证据、结论或研究路线。时间线只展示里程碑，完整实验请查实验全景。

- 实验全景的 comparable 和 ranking_allowed 是独立检查项。二者任一为 false 时列出限制，仅描述各批原始结果。即使输出文件可读回，也不代表核验通过。
