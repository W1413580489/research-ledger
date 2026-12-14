# 从接手到交接

## 初始化或接续

多项目插件在面板建档。仅当用户明确要求在指定全新空目录创建独立本地档案时，使用 `lab --root "新目录" init --name "名称" --objective "目标" --plan "初始计划" --lang zh`。先检查目录，遇到已有文件不要初始化。init 不代替面板绑定。后续按主说明核对 UUID。非空的代码工作区应使用独立的空审阅包目录。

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
