---
name: research-ledger
description: 使用 Research Ledger 研究账本接续档案、查进度、设计或派生实验、登记批次和证据、提交待审决策、对账与交接。适用于已启用账本的科研与工程项目，纯笔记和只读复盘优先使用对应技能。
---

<!-- research-ledger-version: 0.8.0 -->

# 研究账本

仅执行用户授权事项。建档、运行实验、外发数据和修改正式口径分别授权。

## 核对身份与当前进度

- 多项目先查 binding_status。未绑定仅对指定工作区 binding_resume。核对名称、ledger_id 与状态 meta.project_uuid，复用该响应。仅有候选或身份不符时停止写入，禁止猜选、静默切换或自动建档。接续失败用「研究档案身份证」。明确建档才按[流程](references/workflow.md)确认名称、模板、空目录和绑定意愿。
- 固定根 MCP 直接核对状态，勿混用无关会话与档案。本地指定档案先用 lab --root "档案根目录" status 核对名称和 UUID，后续子命令前必加 --root "档案根目录" --expect-project "核实的UUID"。
- 查 seq、科研 08 或工程 06 及 discussions。优先 get_current_status(view="brief")，不同结果较多时可用 window。按需查 full、TIMELINE.md、review_source 或 review_timeline 的 handoff。摘要不授予引用资格。

## 按任务操作

- 草稿先 get_plan 再 draft_plan。授权小试可用草稿。定稿、改目标或冻结版本须提案并等待人审。
- 有清单用 lab reconcile，否则先登记证据再 record_batch。仅据真实输出填写摘要、数值和哈希，保留失败、中断及证据。Agent 仅报 pending_verify，重要或拟引用结论另用 record_claim。personal-dev 每次测试登记，仅改代码未测试免记。可用 validation_scope 和 validation_note 标注实测、模拟及未测范围。通过不证明真实环境可用，也不授权发布。
- 仅打标签前查 get_plan(include_groups=true) 或旧版 list_timeline_groups。归属不明省略，合并须用户确认。仅同档案、权限、计划和已知相同 seq 可复用完整结果。标签见[参数](references/tools.md)。历史仅用 review_timeline 的 history_preview 或 lab history-link 无参数预览。候选不证明归属，关联与撤销由用户本地确认，禁止代输确认词或重写旧摘要。
- 授权维护时按需用 save_discussion 保存重要共识、进展或难重建发现。同主题复用 topic_key 和最新 expected_event_id。AI 建议待确认，分歧标讨论中。讨论不授权执行。只读、闲聊和个人笔记不自动保存。
- 按需查[实例](references/examples.md)、[对象关系与引用资格](references/relationships.md)、[异常处理](references/troubleshooting.md)。仅用户需要且工具可用时调用 note_open、review_open 或 list_pending_proposals。

## 边界与收尾

- 不自批、不读审批凭据、不代核验。完成或哈希一致不代表核准。仅 citable 可直接引用，citable_restricted 须附限制。低于门槛不等于方法无效。
- 禁止直接改数据库、事件、生成视图或 07 索引。历史只追加，补录用 lab backfill。编辑 04 不算入账。正文只用相对路径或 ev://。
- 仅对授权本地档案对账和刷新，先核对清单范围与远端目标。读回批次、结论与证据链接，报告档案、seq、完成项、缺项、冲突、待审、未核实内容及引用边界。
- 用户原话与分析分开。现场笔记用 field-notes，只读复盘用 research-review，复盘不读笔记。
