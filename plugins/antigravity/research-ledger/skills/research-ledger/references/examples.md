# 探索小试示例

以下是格式示例，所有 ID、路径、计数、版本和结果都要按实际情况替换。每个 JSON 块独立传参。

先 get_plan 查 {"plan_id":"pilot-a"}，确认无同名冲突，再 draft_plan。

```json
{"plan_id":"pilot-a","title":"探索分词前处理","is_exploratory":true,"dataset_ref":"sample-v1","protocol_ref":"exact-v1","notes":"比较两种分词规则，计数完全匹配的句子数，单位为句。"}
```

运行后将结果保存为 scores.csv。写入 evidence/runs/run-a/run_manifest.json，artifacts 路径相对于该清单，文件编码 UTF-8 无 BOM。不要在文件内自填 manifest_sha256。执行 lab reconcile，让账本计算哈希并关联证据。第二次独立运行使用另一目录、批次和证据编号。

```json
{"batch_id":"run-a","plan_id":"pilot-a","execution_status":"finished","verification_status":"pending_verify","config_version":"tokenize-a-v1","dataset_ref":"sample-v1","protocol_ref":"exact-v1","summary":{"run_name":"逐句匹配","results":{"exact_count":8}},"artifacts":[{"path":"scores.csv","evidence_id":"scores-a","visibility":"public"}]}
```

若走直接上报路径，不使用上述自动扫描。先上传证据，取返回的 URI。将清单中的 artifacts 替换成 summary 内的 evidence_uris 数组，并在 record_batch 请求中加入真实清单的 manifest_sha256。PowerShell 可用 (Get-FileHash -Algorithm SHA256 -LiteralPath $file).Hash.ToLowerInvariant() 计算。

核对输出后 record_claim。此处假设有 8 句完全匹配。

```json
{"pool_id":"sample-v1","comparison_id":"tokenize","metric_name":"exact_count","evidence_version":"scores-v1","batch_id":"run-a","value_text":"8 句","numeric_value":8}
```

若用户要求将探索方案提交定稿，使用 propose_gated_change。保留实际方案字段，获批前只汇报待审。正式验证须另行明确门槛和冻结版本。

```json
{"topic_key":"plan-pilot-a","event_type":"approve_experiment_plan","title":"探索分词前处理","grant_scope":"仅限 pilot-a 探索方案第一版","payload":{"plan_id":"pilot-a","title":"探索分词前处理","version":1,"is_exploratory":true,"dataset_ref":"sample-v1","protocol_ref":"exact-v1","notes":"比较两种分词规则，计数完全匹配的句子数，单位为句。"}}
```

读回 review_experiments 可传 {"plan_id":"pilot-a"}。review_timeline 可传 {"at_seq":3} 查看该时点。使用实际 seq。

## 可选分组示例

先查 list_timeline_groups。以下两行仅供确认需要新建时合入 summary。旧服务省略。

```jsonl
{"timeline_group":{"task_title":"分词对匹配的影响","group_title":"规则 A 重复实验"}}
{"timeline_group":{"task_title":"历史回放","group_title":"回归测试"}}
```
