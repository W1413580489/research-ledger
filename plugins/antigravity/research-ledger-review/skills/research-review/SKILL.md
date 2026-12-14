---
name: research-review
description: 对 Research Ledger 做只读研究复盘、实验全景比较、路线图溯源与历史时间线回放。适用于核实研究进度、关联和引用边界，不修改账本。
---

# 研究复盘

1. 核对研究档案身份证。多项目用 binding_status 核对项目名、ledger_id。未绑定只用 binding_resume 接续用户明确指定工作区的现有锚点，失败请用户在面板选择。固定根按已确认档案操作。本地用 lab --root 档案目录 status 核对 UUID。lab --root 档案目录 --expect-project UUID call 工具名 --input 文件名 接收 UTF-8 JSON 对象，无参省略 --input，用 --schema 看参数。
2. 用户确需面板时 review_open。查主线用 review_roadmap({})，同时检查 unlinked.plans、batches 和 failures。正式批准或明确派生自获批方案才进入主线。未关联仍可有实验，不依据时间推断因果。
3. 查批次用 review_experiments({})，核对 total_runs 与 filtered_runs。可传 plan_id 或 baseline_batch_id、compare_batch_ids。分开报告执行、校验、引用状态。数据、协议、配置、指标单位或证据版本缺失或不一致时解释差异，不做排名。未核准或暂缓引用的结果不能作为正式结论。
4. review_timeline({}) 默认最近里程碑，可能早于最新 ledger_seq。指定 at_seq 回放时，区分 selected_seq、state_at_seq 与 later_changes。只在有当时证据时还原理由；无快照标记无法还原。草稿和普通指标不逐条出现在里程碑中。
5. review_source 传 doc_id（如 TIMELINE、05）和可选 record_id，或 evidence_ref（ev:// URI）。核对返回的来源、权限与截断信息。严格只读，不读 notes/，不批准或写入任何记录。
