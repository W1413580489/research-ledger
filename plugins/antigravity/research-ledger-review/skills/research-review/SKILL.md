---
name: research-review
description: 对 Research Ledger 做只读研究复盘、实验全景比较、路线图溯源与历史时间线回放。适用于核实研究进度、关联和引用边界，不修改账本。
---

<!-- research-ledger-version: 0.5.0.dev0 -->

# 研究复盘

1. 核对研究档案身份证。多项目用 binding_status 核对项目名、ledger_id。未绑定只用 binding_resume 接续用户明确指定工作区的现有锚点，失败请用户在面板选择。固定根按已确认档案操作。本地用 lab --root 档案目录 status 核对 UUID。lab --root 档案目录 --expect-project UUID call 工具名 --input 文件名 接收 UTF-8 JSON 对象，无参省略 --input，用 --schema 看参数。
2. 用户确需面板时 review_open。查主线用 review_roadmap({})，同时检查 unlinked.plans、batches 和 failures。正式批准或明确派生自获批方案才进入主线。未关联仍可有实验，不依据时间推断因果。
3. 查批次用 review_experiments({})，核对 total_runs 与 filtered_runs。可传 plan_id 或 baseline_batch_id、compare_batch_ids。分开报告执行、校验、引用状态。数据、协议、配置、指标单位或证据版本缺失或不一致时解释差异，不做排名。未核准或暂缓引用的结果不能作为正式结论。
4. review_timeline({}) 默认最近里程碑，可能早于最新 ledger_seq。指定 at_seq 回放时，区分 selected_seq、state_at_seq 与 later_changes。只在有当时证据时还原理由；无快照标记无法还原。草稿和普通指标不逐条出现在里程碑中。
   交接时优先检查 schema 是否支持 handoff。单独用 review_timeline({"handoff":true}) 查看当前任务、未归组运行和无对应批次的提醒。可加 task_id、plan_id 和 at_seq。核对截止序号、历史异常与当前异常。各类入口最多三个，未显示不等于无证据。按原序号复查，再按权限读取证据。摘要不授予引用资格。
   若工具 schema 支持 grouped，可用 review_timeline({"grouped":true}) 获取任务、实验或验证组和独立运行索引。没有明确分组的事件仍单列。按 sequences 中的序号用原回放核对异常和证据，不能据分组推断整体通过。旧服务沿用默认回放。
   支持时单独调用 review_timeline({"history_preview":true})，可加 at_seq。列明候选理由、成员、异常、未归类项与生效关联。缺失版本不能视为已核实。预览不授权写入，关联或撤销由用户在本地终端核对后确认。
5. review_source 传 doc_id（如 TIMELINE、05）和可选 record_id，或 evidence_ref（ev:// URI）。核对返回的来源、权限与截断信息。严格只读，不读 notes/，不批准或写入任何记录。
