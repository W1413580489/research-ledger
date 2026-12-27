---
name: research-ledger
description: 使用 Research Ledger 研究账本接续档案、查进度、设计或派生实验、登记批次和证据、提交待审决策、对账与交接。适用于已启用账本的科研与工程项目，纯笔记和只读复盘优先使用对应技能。
---

<!-- research-ledger-version: 0.7.0 -->

# 研究账本

只执行用户要求的部分。建档、运行实验、外发数据、修改正式口径是独立授权事项。先确认目标，再选择接口。

## 身份与入口

- 多项目先查 binding_status。未绑定只对用户指定工作区调用 binding_resume。核对项目名、ledger_id 与所选状态响应的 meta.project_uuid，复用同一响应查看进度。身份不符或仅有候选时停止写入，不猜选、不自行切换。
- 仅用户明确要建档时按 [流程](references/workflow.md) 补齐名称、模板、空目录和绑定意愿。接续失败可用「研究档案身份证」选择已有档案，不自动建档。
- 本地已指定档案可用配套 CLI。先执行 `lab --root "档案根目录" status`，核对名称和 UUID。后续在 lab 后、子命令前一律加 `--root "档案根目录" --expect-project "核实的UUID"`。不要把不相关的 MCP 会话和 CLI 档案混用。固定根 MCP 直接核对状态。首次建档见 [流程](references/workflow.md)。
- 核对当前进度（科研 08、工程 06）和 seq。服务支持时日常接续优先用 get_current_status(view="brief")，同时看 discussions。按需查 full、TIMELINE.md 或 review_source。保留冲突与引用边界，说明无法核实的内容。

长历史可按需用 review_timeline 的 handoff 查任务、异常与证据入口。摘要不授予引用资格。

**讨论接续**：获授权维护时，按需用 save_discussion 保存重要共识、进展变化或难以重建的发现。同主题复用 topic_key 与最新 expected_event_id。AI 建议待确认，分歧标讨论中，讨论不授权执行。只读任务、闲聊与个人笔记不自动保存。

## 新运行分组（可选）

仅打标签前查目录。支持时用 get_plan(include_groups=true) 合查，旧版用 list_timeline_groups。同档案、权限、计划和已知相同 seq 可复用完整结果。归属不明省略标签，合并须用户确认。参数见 references/tools.md。

历史整理只用 review_timeline 的 history_preview 或 lab history-link 无参数预览。候选并不证明任务归属。关联和撤销留给用户在本地终端确认，禁止代输确认词或重写旧摘要。

## 工程项目入账（仅 personal-dev）

- 仅改代码且没有运行验证时，无需额外打卡。
- 每次测试用 lab reconcile 或 record_batch 登记批次、结果摘要与证据，含失败及中断。重要或拟引用的结论另用 record_claim。不得编造指标。
- 批次 summary 可填 validation_scope（多选）和 validation_note（已测范围及未测事项）。自动化、模拟和实机可同时存在，不能从通过状态推断真实环境或发布许可。登记后读回核对批次、结论与证据，未成功入账时明确指出缺项。

## 工作路由

1. 按需查 [流程](references/workflow.md) 或 [参数](references/tools.md)。新建或修改草稿前查 get_plan，再 draft_plan。正式研究涉及定稿、切换目标或冻结版本时提交提案并等待人审。已授权的探索小试可在草稿下执行。
2. 记账优先选一条路径。已有本地运行清单时用 lab reconcile。直接上报时先登记证据，再 record_batch，按需 record_claim。读 [实例](references/examples.md) 获取可替换的 JSON，所有数值、摘要和哈希必须来自真实输出。
3. 需要建立父子关系、解释未关联、判断引用资格时读 [对象关系](references/relationships.md)。遇到未绑定、权限、重复、冲突或中断时读 [异常处理](references/troubleshooting.md)。
4. 收尾核对读回、证据链接、批次与结论状态。仅对授权本地档案执行对账和刷新。报告档案、seq、实际完成项、未完成项、待审事项和可引用边界。仅在用户需要且工具可用时调用 note_open、review_open 或 list_pending_proposals。

## 不可越过的边界

- 不自批、不读取审批凭据、不代核验。Agent 登记批次用 pending_verify。即使运行完成、文件哈希正确，结论也可能仍未核准。仅 citable 可直接引用，citable_restricted 必须附限制。低于门槛不等于方法无效。
- 禁止直接改数据库、事件、生成视图或 07 索引。追加型历史正文不覆写，补录用 lab backfill。方案用正式接口，勿把编辑 04 文本当成入账。档案正文只用相对路径或 ev:// 引用。
- 用户原话与分析分开。现场笔记用 field-notes；只读复盘用 research-review。复盘不读取笔记。
