---
name: field-notes
description: 在 Research Ledger 科研现场笔记中按用户原话保存摘录、检索与整理分桶。适用于“原文记下”“找回笔记”，不负责正式结果登记。
---

<!-- research-ledger-version: 0.5.0.dev0 -->

# 科研现场笔记

1. 核对研究档案身份证。多项目先 binding_status 核对项目名和 ledger_id。未绑定只用 binding_resume 接续用户明确指定工作区的现有锚点，否则请用户在面板选择。独立笔记模式不要求新建科研账本。固定档案按指定路径核实。本地配套 CLI 可用 lab --root 档案目录 status，后续 lab --root 档案目录 --expect-project UUID call 工具名 --input 文件名（UTF-8 JSON，--schema 查字段）。
2. 仅在用户明确要求保存时调用 note_capture。excerpt_verbatim 逐字复制所选文字，保留标点换行。缺少选段就先问，不自行编写用户意图。human_intent_verbatim 和 user_prompts_verbatim 只放明确提供的原话。未选桶省略 bucket，默认未分类。禁止夹带 summary、analysis、interpretation 或 tags。
3. 示例请求为 {"excerpt_verbatim":"雨后样本另存一份。"}，仅演示格式。返回真实 bucket_label 和 id。需要验证时 note_pull 传 query 和 include_ai_speculation=false，核对 id、原文和桶。重试前先查重。只读用户指定范围，原文与当前分析分开。
4. 用户要求浏览面板时用 note_open。整理、移桶或提升到方案仅在明确请求时使用 note_mark、note_manage_buckets 或 note_promote，先核对 schema 与目标。笔记本身不会变成正式结论或批准记录。
