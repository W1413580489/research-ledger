---
name: research-ledger
description: 使用 Research Ledger 研究账本接续档案、查进度、设计或派生实验、登记批次和证据、提交待审决策、对账与交接。适用于已启用账本的科研与工程项目，纯笔记和只读复盘优先使用对应技能。
---

<!-- research-ledger-version: 0.5.0.dev0 -->

# 研究账本

只执行用户要求的部分。建档、运行实验、外发数据、修改正式口径是独立授权事项。先确认目标，再选择接口。

## 身份与入口

- 多项目 MCP 先查 `binding_status({})`。未绑定时，只在用户指定的项目工作区调用 `binding_resume({"workspace_path":"工作区完整路径"})`。核对 `binding.project_name`、`ledger_id` 与 `get_current_status({}).meta.project_uuid`。身份不符、锚点失效或只有候选列表时停止写入，不从 known_ledgers 猜选，不自行解绑、切换或调用面板专用工具。
- **未绑定启动引导**：仅在用户明确希望启用新账本或建档、指定工作区返回 no_approved_anchor 时引导。只要求查找或接续旧档案时请用户选择已有档案。用户可随时改用「研究档案身份证」。
  1. 只补问缺失项，优先调用当前宿主可用的结构化问答工具，一次收集最多三题，允许自定义。工具不可用或不能表达所需输入时用同样的精简文本「项目名称 / 模板版本 / 建档文件夹」，可一句回复。用户取消即停止，未提交、默认选中或沉默都不算确认。
  2. 项目名称可选当前文件夹名、文件夹名加当地日期（<dir>-YYYYMMDD）或自定义。模板可选科研版（academic-research，00～08）或工程版（personal-dev，00～06）。
  3. 建档文件夹显示完整路径。当前目录为空才提供当前目录选项，非空优先推荐新建空子目录，科研版用「研究审阅包」，工程版用「项目审阅包」，也可指定其他空目录。模板未知时注明按所选模板确定子目录。已存在的非空目录不可用。
  4. 目录题同时说明原工作区路径、默认绑定工作区并写入 .research-ledger.json 的效果，允许选择仅当前会话。用户已明确三项及持久化意愿时直接按[流程](references/workflow.md)建档，未同意持久化时不写工作区关联。仅当前会话由用户在面板完成，缺少可靠会话 ID 时提示不可用，不能自动升级为持久绑定。
- 本地已指定档案可用配套 CLI。先执行 `lab --root "档案根目录" status`，核对名称和 UUID。后续在 lab 后、子命令前一律加 `--root "档案根目录" --expect-project "核实的UUID"`。不要把不相关的 MCP 会话和 CLI 档案混用。固定根 MCP 直接核对状态。首次建档见 [流程](references/workflow.md)。
- 读当前进度（科研 08，工程 06）和 TIMELINE.md，记下 seq、主线、数据和协议版本、冲突与引用限制。MCP 取 get_current_status 和 review_source，无法访问的内容明确注明。只读任务到此按需查询，勿顺手写入。

**交接摘要**：接手较长历史时，先核对当前档案和进度。若复盘工具声明支持 handoff，可用 review_timeline({"handoff":true}) 查看任务、异常和可见证据入口，再按任务或原序号核对。样例链接有上限，未归组运行单列，不能据此核准或引用。旧服务沿用原查询。

**讨论接续**：接手先查 get_current_status 的 discussions 和设计文档草稿区。获授权维护项目时，收尾主动用 save_discussion 暂存可跨会话复用的完整方案、优先级或分歧，注明来源、理由和待决项。同主题复用 topic_key，更新传最新 expected_event_id。AI 建议默认待用户确认，分歧标讨论中。沉默、要求记录或方案完整都不代表同意。讨论不授权执行，不替代正式审批。普通闲聊、个人笔记和只读任务不自动保存。

## 新运行分组（可选）

新运行登记前必须先查 list_timeline_groups(plan_id)。同数据和协议下优先在 summary.timeline_group 复用 task_id 和 group_id。新建只给标题，由服务端分配 ID。每次运行单独登记。同批次同清单更新状态、归属不明或旧服务不支持时省略标签。不得代替用户确认合并。 工程按目标与验证类型、科研按问题与实验设计分组，见 references/tools.md。

历史整理只用 review_timeline 的 history_preview 或 lab history-link 无参数预览。候选并不证明任务归属。关联和撤销留给用户在本地终端确认，禁止代输确认词或重写旧摘要。

## 工程项目入账（仅 personal-dev）

- 仅讨论方案、优先级、共识或分歧时使用 save_discussion。只有代码改动且没有运行验证时，无需额外打卡。
- 凡已运行测试、回归或实机验证，成功、失败、中断都必须入账。按一次运行登记一个批次，有清单用 lab reconcile，否则用 record_batch。对每项可追溯结果用 record_claim 登记，含失败结果。中断无可核实结果时保留批次、日志和缺失原因，禁止编造指标。讨论摘要和手写进度不能代替证据。
- 批次 summary 可填 validation_scope（多选）和 validation_note（已测范围及未测事项）。自动化、模拟和实机可同时存在，不能从通过状态推断真实环境或发布许可。登记后读回核对批次、结论与证据，未成功入账时明确指出缺项。

## 工作路由

1. 设计或执行实验时读 [完整流程](references/workflow.md) 和 [接口与参数](references/tools.md)。先 get_plan，再 draft_plan。正式研究涉及定稿、切换目标或冻结版本时提交提案并等待人审。已授权的探索小试可在草稿下执行。
2. 记账优先选一条路径。已有本地运行清单时用 lab reconcile。直接上报时先登记证据，再 record_batch，最后 record_claim。读 [实例](references/examples.md) 获取可替换的 JSON，所有数值、摘要和哈希必须来自真实输出。
3. 需要建立父子关系、解释未关联、判断引用资格时读 [对象关系](references/relationships.md)。遇到未绑定、权限、重复、冲突或中断时读 [异常处理](references/troubleshooting.md)。
4. 收尾核对读回、证据链接、批次与结论状态。仅对授权本地档案执行对账和刷新。报告档案、seq、实际完成项、未完成项、待审事项和可引用边界。按需建议打开面板，用户明确要求时调用 note_open、review_open 或 list_pending_proposals。

## 不可越过的边界

- 不自批、不读取审批凭据、不代核验。Agent 登记批次用 pending_verify。即使运行完成、文件哈希正确，结论也可能仍未核准。仅 citable 可直接引用，citable_restricted 必须附限制。低于门槛不等于方法无效。
- 禁止直接改数据库、事件、生成视图或 07 索引。追加型历史正文不覆写，补录用 lab backfill。方案用正式接口，勿把编辑 04 文本当成入账。档案正文只用相对路径或 ev:// 引用。
- 用户原话与分析分开。现场笔记用 field-notes；只读复盘用 research-review。复盘不读取笔记。
