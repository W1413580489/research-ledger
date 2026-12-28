# Research Ledger 0.8.0

## 分页查询与批次读回

- 同类运行优先用 `brief`，核对整段历史用 `full` 或 `compact`。长历史只查近期时用 `get_current_status(view="window")`，默认十条。按计划筛选用 `plan_id`。全局异常查询去掉计划过滤并加 `attention_only=true`。注意 batch_page 的全局异常数和待核验数。窗口只限制批次，仍需扫描历史。
- `list_evidence(view="summary", limit=100)` 保留可见证据的编号和哈希。按编号查详情。两类分页均按 next_offset 续读，序号变化时从头读取。查完所有页可能更贵。
- 全目录对账可加 `--summary` 缩短回执。只需登记并核对指定批次时，在已核对身份的本地档案使用 `lab --root ROOT --expect-project UUID reconcile --readback BATCH_ID`。每批对应 evidence/runs/BATCH_ID/run_manifest.json，可重复指定。仅用于获准公开的证据与 pending_verify 清单，由程序生成清单指纹和证据链接。禁止与远端或 --summary 合用。
- 定向读回跳过其他清单。多项失败可能已部分入账，先查现有记录再重试。需要最新讨论、冲突或全局进度时另查状态。读回不会核准结论。既有档案规则保持原样。
- 精简项目规则与技能。改进双语进度说明和 Windows 插件目录锁定时的升级处理。

## Paged reads and batch readback

- Use brief for repeated runs, full or compact for all IDs, and window for the latest ten. Filter by plan_id or omit it and request attention_only=true for global alerts. Check global counts. Windowing still scans history.
- Request list_evidence(view="summary", limit=100) for visible IDs and hashes. Follow next_offset for both page types. Restart if the ledger sequence changes. Reading every page can cost more.
- Use reconcile --summary for shorter directory receipts. For named local runs use lab --root ROOT --expect-project UUID reconcile --readback BATCH_ID. Repeat the flag for multiple evidence/runs/BATCH_ID/run_manifest.json files. Use pending_verify manifests with authorized public evidence only. Let the tool derive hashes and links. Remote mode and --summary are incompatible with readback.
- Other manifests are skipped. Check for partial writes before retrying. Query global progress separately for discussions and conflicts. Readback grants no approval. Existing project rules remain unchanged.
- Shorter skill and project guidance, clearer bilingual progress labels and a Windows upgrade fallback for locked plugin directories.
