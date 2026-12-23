# 从接手到交接

## 初始化或接续

确认项目名、模板和空目标目录（或尚不存在的新目录），核实原工作区和绑定意愿。用户同意持久化后，用与本机 MCP 共用登记目录的配套 CLI 执行：

`lab bind create --workspace "原工作区绝对路径" --ledger "目标目录绝对路径" --name "项目名" --profile academic-research --lang zh`

工程版改用 personal-dev。自定义登记目录时把 --bindings-dir 放在 bind 后、create 前。目标和计划可用 --objective、--plan 提供，缺省为待补充占位，不代表用户已确定。随后从**原工作区**调用 binding_resume，核对返回的名称、ledger_id 与建档结果和 get_current_status 的 meta.project_uuid，再读科研 08 或工程 06 及 TIMELINE.md。已建档但绑定失败时保留目录，提示在面板关联已有档案，禁止重复初始化。远程服务、旧 CLI 或登记目录不一致时改由用户在面板完成。无会话和窗口且无匹配宿主工作区时不能声称 MCP 已接续。

用户明确要求独立本地建档时，先核查空目录，再用 `lab --root "新目录" init --name "名称" --objective "目标" --plan "初始计划" --profile academic-research --lang zh`，不绑定父工作区。仅当前会话不会写工作区关联，但档案本身仍保存在磁盘，同目录账本可被再次发现。

## 计划与授权

核对现行目标，记录问题、样本范围、对照、指标方向与单位、停止条件。查 get_plan，创建新 ID 或显式替换未定稿草稿。草稿可用 notes 保存设计和风险。仅在有明确来源时设置 derived_from。查回完整字段，确认未误改其他方案。

- 用户授权的小规模探索可用 is_exploratory=true，清楚标注探索性质。不得用它规避正式审批。
- 正式实验先核对已经冻结的数据、协议、已获批的方案和适用门槛。若需变更，向人提交具体提案。未批准前可继续独立的准备工作，不能假定新口径生效。获批后重新查状态和方案，尤其核对版本及批复范围。
- 只登记既有结果时不重跑。用户授权运行时才执行，保留输入版本、命令、代码版本、随机种子、实际输出与失败日志。实验执行依靠项目自己的程序，账本只登记。

## 证据和批次

任选一种方法，避免同一批次重复上报。

**本地清单**：按 [示例](examples.md) 将每批次的清单与产物放在档案 evidence/runs/批次ID/ 下。先检查扫描范围内所有 run_manifest.json 都属于获授权的对账范围，确认环境变量 RESEARCH_LEDGER_REMOTE_URL 未指向未授权服务器。执行 lab reconcile，检查 ingested_batches、uploaded_evidence、local_only_evidence，核对每个声明文件都存在且可以读回。相同批次和清单摘要会跳过，不能凭 changed=false 推定证据齐全。

**直接登记**：把已授权证据交给 upload_evidence 或 lab evidence register。记录返回的 ev:// URI 和 SHA-256。保存真实清单，按最终文件字节算 SHA-256，record_batch 的 summary.evidence_uris 填证据 URI 数组。CLI 直接登记的清单放在自动扫描范围外。MCP 不提供任意服务器文件扫描能力。

## 结论、对账和复盘

- 仅登记可追溯的指标。每条结论对应一个已登记的批次，明确单位、分子分母与版本，读回 claim_id、threshold_notices 和冲突情况。没有可用指标的中断批次只记录状态及日志。
- 本地写入后在授权范围内 lab reconcile，再 lab render。检查 get_current_status、review_experiments、list_evidence、review_timeline 和必要的 review_source。远程只有 MCP 时按接口读回，不声称已扫描本地文件。
- 用 list_pending_proposals 核对待审卡。用户要求正式交付时查看 lab export --help，按授权范围导出并核对内容，禁止自行外发。交接列出下一步及其前置条件。

## 首次登记前检查

新运行登记前必须先查 list_timeline_groups(plan_id)。同数据和协议下优先在 summary.timeline_group 复用 task_id 和 group_id。新建只给标题，由服务端分配 ID。每次运行单独登记。同批次同清单更新状态、归属不明或旧服务不支持时省略标签。不得代替用户确认合并。 在计算清单摘要前合入标签，保留证据引用。没有执行就不登记批次，不为整理历史重传清单或伪造状态变化。
