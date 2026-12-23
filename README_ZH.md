<div align="center">

# Research Ledger

**多 Agent 科研实验记录与项目协同记忆库（Skill + MCP）**

让不同 AI 助手与客户端共享同一份可核验的实验账本与最新进度，彻底告别手动复制转发。

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

**核心文档**：[English README](README.md) · [5 分钟上手教程](docs/TUTORIAL_ZH.md) · [多客户端接入指南](docs/CLIENT_SETUP.md) · [存量项目迁移指南](docs/MIGRATION.md) · [中英双语术语词典](docs/GLOSSARY.md)

**扩展与插件**：[科研现场笔记](docs/FIELD_NOTES.md) · [研究复盘](docs/RESEARCH_REVIEW.md) · [Codex 本地插件](plugins/codex/README.md) · [Agent 科研工作流](src/research_ledger/data/templates/references/workflow.md)

</div>

**日常使用请下载[最新正式版](https://github.com/W1413580489/research-ledger/releases/latest)。** 当前稳定版为 0.4.2。main 分支的 0.5.0.dev0 供提前试用，安装稳定版不会获得下方的新功能。

---

## 为什么需要 Research Ledger？

在科研实验或复杂项目开发过程中，你往往需要在多个会话、多个 Agent 甚至不同客户端之间来回切换——**一个跑实验、一个做独立复核、一个写论文初稿、一个写下一轮代码**。如果缺少统一的记录与权限机制，你很快就会沦为“人肉传话筒”，反复手动转发聊天上下文，同时面临**历史实验被误覆写、不同会话数字口径打架、踩过的坑反复重踩、本机路径换端断链**等问题。

**Research Ledger 把多 Agent 协作沉淀为一套可追溯、自动同步、防越权的共享记忆层：**

- **支撑论文初稿写作**：每条可引用数字精确绑定到「题池、对照组、指标、证据版本、批次」，严格区分 `可引用（正式口径）`、`受限可引用（必带解释边界）`、`暂缓引用` 与 `未核准`，让写论文的 Agent 不再乱编或误引过期数字；

- **全链路研究复盘与防踩坑**：自动维护演进时间线，结构化沉淀技术故障、未达预登记门槛的待查项、事后效度降级与被放弃的死胡同路线，避免新接手的 Agent 重复走老路；

- **辅助下一轮实验设计与零复述交接**：任何新会话打开唯一现行入口 `08-当前研究进度.md`，就能一眼看清当前主线、冻结基线、待裁决冲突与下一步计划，无需人工重述历史；

- **同样适用于个人项目开发**：一键切换 `--profile personal-dev`，即可用同一套引擎沉淀项目愿景、架构决策（ADR）、迭代测试验证与避坑录。

### 端到端全流程：跑实验 → 自动入账 → 换 Agent 接手

![从方案到人工裁决的五个环节](docs/images/lifecycle-flow-zh.svg)

---

## 双形态接入（内置 Skill + MCP）

本仓库同时提供**本地 `Skill`** 与 **跨客户端 `MCP` 服务**两种即插即用的协同方式，底层共用一套零外部依赖的 Python 核心引擎：

- **本地 `Skill` + Git 工作区模式（`SKILL.md` + `AGENTS.md` + `lab` CLI + Git 防呆钩子）**：适合已经在同一本地工作区或 Git 仓库内进行多 Agent 协同的用户；

- **跨客户端 `MCP` 服务模式（`research-ledger-mcp`，支持 `stdio` 与 Streamable HTTP）**：适合在 **Antigravity、Codex（本地插件 / CLI）、TRAE IDE / TraeWork、WorkBuddy、CodeBuddy Code Web UI、DeepSeek Harness、Claude Code、Cursor** 等不同客户端之间、甚至跨多台电脑协作且没有共享目录的场景。

### 0.4.1 工程验证记录

仅 personal-dev 使用工程术语。方案讨论用 save_discussion 接续。实际测试、回归和实机验证必须登记批次及可核实的结果。通过 record_batch 或本地清单配合 lab reconcile 登记批次，再用 record_claim 记录结果，包括失败。没有实测结果时记录中断和证据，不编造数值。

批次 summary 可增加 validation_scope（多选，例如 automated、simulated、real_client、real_device、production、manual）和 validation_note（覆盖范围与未测条件）。两者不参与实验参数比较，不代替工件校验、结论边界或发布许可。缺失显示“未标注”。旧工程档案升级后在已核对身份的目标账本运行 lab render，06 刷新，03 仅追加。已安装的客户端 Skill 需同步更新。

### 0.5.0 开发版 · 时间线分组、交接摘要与升级检查

跨会话接手时，优先使用[任务交接摘要](docs/RESEARCH_REVIEW.md#task-handoff)查看进度、异常和证据入口。

**试用方式**  在独立的 Python 3.11+ 虚拟环境中运行以下命令，先用账本副本验证。命令只安装服务端和 CLI，已运行的 MCP 客户端需切换到新环境并重启。

```sh
python -m pip install "https://github.com/W1413580489/research-ledger/archive/8e978473810af62c8222de0b9a0ddf9c21f8022d.zip"
lab version
```

复盘工具支持可选的分组查询。只有明确标注任务和验证组的批次才会归组，原始时间线和证据保持不变。复盘面板可在「项目历程」「实验与验收」「全部记录」之间切换；没有分组信息的历史记录仍逐条展示。支持时可在[登记新运行](docs/RESEARCH_REVIEW.md#grouped-timeline-index)时填写 `summary.timeline_group`。[查看运行截图](docs/images/review-050-tasks-zh.png)。已安装的本地 Skill 副本需要单独更新，发布新版不会自动替换它们。[更新方案与升级说明](docs/ROADMAP_050_ZH.md) 登记前先按计划[查询和复用分组](docs/GROUPS.md)，新建时由服务端分配 ID。

旧批次可在[历史整理预览](docs/RESEARCH_REVIEW.md#history-preview)中核对候选，关联和撤销由用户在本地确认。

开发版可用 `lab version` 查看实际加载版本，用 `lab doctor` 离线检查。仅在需要联网核对稳定版时执行 `lab update --check`。[升级与回退](docs/CLIENT_SETUP.md#offline-diagnostics)

在复盘时间线选择[交接摘要](docs/RESEARCH_REVIEW.md#task-handoff)，查看任务时间范围、仍需处理的问题和证据。文本客户端可单独请求 `review_timeline({"handoff":true})`。

### 0.4.2 第一次建档，先告诉 AI 你要做什么

启用多项目服务和研究账本 Skill 后，在项目目录里说：

> 帮我给当前项目建立科研版账本，项目名叫「草莓病斑识别研究」。

AI 只补问缺少的信息。宿主提供问答卡片时可以点选，也可以用文字回复「在当前目录下新建研究审阅包，绑定当前工作区」。已有档案时，请直接说「接续这个工作区的已有账本」。

支持 MCP Apps 的客户端还可以打开插件面板，在「研究档案身份证」中选择目录、名称和模板。下图中两个路径相同，科研档案将存入工作区下的 `研究审阅包`，工程版则存入 `项目审阅包`。

<p align="center"><img src="docs/images/archive-setup-zh.png" width="520" alt="研究档案身份证首次设置，科研版模板，默认绑定工作区"></p>

*Edge 运行插件面板的实际截图，使用模拟宿主和示例数据。宿主原生问答卡片的外观与可用性因客户端而异。*

- **绑定工作区（默认）** 会在确认后写入 `.research-ledger.json`。换新对话后从原工作区接续，核对项目名和 UUID。
- **仅当前会话** 适合临时查看，需要可靠的会话标识。它不写工作区关联，已创建的档案仍保存在磁盘。

[首次建档和接续教程](docs/TUTORIAL_ZH.md) · [客户端兼容性](docs/CLIENT_SETUP.md#desktop-client-compatibility)

---

## 系统架构总览

![Codex、Antigravity 和 CLI 访问同一档案及其进度、复盘与提案](docs/images/architecture-overview-zh.svg)

---

## 候选决策审阅与人工审批机制

### 1. 待审候选决策卡（`pending`）与自动生成的 `08` 当前进度页

![待审的探索方案，Agent 会话只读](docs/images/workflow-preview-zh.png)

### 2. 只读查看与人工审批的权限隔离

上图是 **Agent 会话中的只读审阅面板**。为防止 Agent 越权自批，在默认 `stdio` 或 `agent` Token 会话下，服务端会隐藏并 `403` 拦截全部审批工具，面板仅用于查看待审卡与变更摘要。

真正的人工审批（批准、编辑 JSON 后批准、暂缓、丢弃）通过独立人类通道完成：

- **本地桌面审批窗口（推荐）**：在账本所在电脑运行 `lab --root ./my-study review --gui`（零端口、无浏览器桥接的本地桌面窗口），处理后回到面板点击刷新即可同步；

- **终端交互面板**：运行 `lab --root ./my-study review`（支持本地，或加 `--remote <url>` 远程审批）；

- **独立 `human_approver` HTTP 通道 / Git PR**：仅当 MCP 客户端使用独立 `human_approver` 凭据连接 HTTP 服务时，MCP Apps 面板才会解锁操作按钮；Git 模式下亦可结合 PR 审阅。

已批准的变更会自动反映到 `08` 当前进度页与 `07` 决策索引。若待审内容在核对期间已被更新，`PROPOSAL_STALE` 会拦截审批并提示重新核对差异；任何越权审批一律返回 `403`。

---

> **关于以下两个可选扩展**：Codex 本地插件与 Antigravity 全功能包默认已包含「科研现场笔记」和「研究复盘」。下文的按需启用说明适用于单独配置 `research-ledger-mcp` 或按模块独立安装插件的用户。本文所有面板截图均使用合成数据。

## 可选扩展一：科研现场笔记（Field Notes · 按需启用）

> **默认不开启，按需选用**：`research-ledger-mcp` 默认以 **`--mode core`** 启动，仅加载核心科研账本工具与审批面板；只有当你确实需要跨 AI 随手记录灵感、反例或论文素材时，再按需开启 **Field Notes** 扩展。

![现场笔记中的未分类、支持证据、反例与风险等分桶](docs/images/field-notes-preview-zh.png)

- **只粘贴原文即可保存**：未选分桶时自动保存到「未分类」。用 `note_open` 打开面板后，点击「查看」先看分桶与计数，只有点进分桶或搜索才读取历史正文，避免上下文污染；

- **零 AI 摘要污染 + 正文不可变锁**：只原字保存你选中的摘录与简短意图，自动落盘到可自定义物理分桶（`notes/<分桶>/`）并自动快照当前 `ledger_seq` 与 Git 分支；服务端硬拒 AI 摘要/解读字段，并以 `immutable_sha256` 锁定正文防篡改；

- **中英双语卡片式交互（`--lang zh` / `--lang en`）**：简洁双栏速记页（保存后自动完整复位），查看页顶部仅保留搜索，支持卡片原地编辑、非空删桶弹窗确认（内容自动迁入「归档」零丢件）及纯文字易读排版；

- **与正式账本严格物理隔离**：`notes/` 绝不进入 `08`、`TIMELINE.md` 与 `lab export --mode formal`，`blind_reviewer` 角色调用一律返回 `403`。

### 按需启用方式

1. **交互式配置向导**：运行 `lab --root ./my-study setup`，一步自选语言版本（中文 / English）、目标客户端以及是否开启 Field Notes；

2. **CLI / MCP 参数启用**：启动或生成配置时附加 `--with-notes`（或 `--mode full` 与主账本共用）、`--mode notes-only`（脱离 `00~08` 独立使用），或运行 `lab --root ./my-study note ui --open` 打开本机浏览器窗口；

3. **Antigravity 独立插件**：可将核心插件 [plugins/antigravity/research-ledger](plugins/antigravity/research-ledger) 与现场笔记扩展 [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes) 按需分别安装。详见 [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md)。

---

## 可选扩展二：研究复盘（Research Review · 严格只读）

> **独立只读扩展**：研究复盘可独立安装于核心账本之上，**不依赖 Field Notes，绝不读取 `notes/`，不修改台账或文档，也不暴露任何审批或写入接口**。

打开面板可直达三大只读视图：

- **研究路线演进图（`#roadmap`）与实验全景对比（`#experiments`）**：已批准方案及其明确派生的方案进入主线，独立草稿保留在「未关联」中，相关批次仍可在「实验全景与横向对比」查看。下图的两批实验均已结束，工件仍待校验，指标也尚未核准，因此不能直接引用。

![研究复盘的实验表格，两次运行都结束，工件待校验，指标未核准](docs/images/experiments-zh.png)

- **研究时间线回放（`#timeline`）** 可按项目历程、实验与验收或全部记录查看。下图为 0.5.0 开发版合成示例。“练习设计”包含 3 个验证组、9 次运行，其中 2 次待核验，1 次曾异常或中断。

![项目历程与验证组概览](docs/images/review-050-tasks-zh.png)

[实验与验收](docs/images/review-050-groups-zh.png) · [全部记录](docs/images/review-050-replay-zh.png) · [交接摘要](docs/images/review-050-handoff-zh.png)

### 按需启用方式

1. **MCP 服务参数**：在核心服务旁附加 `--with-review`，或使用 `--mode review-only` 启动独立只读服务；

2. **本机浏览器大窗**：运行 `lab --root ./my-study review-ui --open`（仅监听 `127.0.0.1`，闲置自动退出，也可 `--create-launcher` 生成无终端快捷方式）；

3. **Antigravity 独立插件**：单独安装 [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review)。详见 [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md)。

---

## 核心文档结构（`00~08` 明细与双模板对照）

### 1. 科研与论文实验模板包（`academic-research`，默认，支持 `--lang zh` / `--lang en`）

每个科研工作区由**不占编号的入口/自动视图 + 固定核心骨架 `00~08` + 可选扩展附录 + 只读原始证据**四层组成：

| 文件 / 目录 | 具体职责与内容 | 文档写入规则 |
| --- | --- | --- |
| `AGENTS.md` | 给 Agent 看的协同规范、读写红线与交接检查清单 | 固定规范 |
| `README.md` | 面向人类与审阅者的导航目录、自动校验过的相对链接与证据概览 | 自动生成（只读） |
| `TIMELINE.md` | 按时间线自动串联全项目里程碑、实验批次、负结果与关键转向 | 自动生成（只读） |
| `00-研究计划.md` | 立项路线、里程碑规划与后续范围修订（保留原计划，修订追加） | 只追加留痕（改现行指针需批准） |
| `01-核心研究目的.md` | 核心研究问题、假设演进与实验结论的解释边界 | 只追加留痕（改现行指针需批准） |
| `02-相关文献.md` | 文献线索、基线方法对照与论文引用溯源 | 自由编辑 |
| `03-数据集来源及预处理.md` | 正式题单、纳入/排除规则、冻结 SHA-256 指纹与隔离边界 | 只追加留痕（切换正式版需批准） |
| `04-待开展实验及具体设计.md` | 拆分为**草稿区**（自由迭代覆盖）与**已定稿区**（含预登记门槛，改版只能分叉新版本） | 分区管理（定稿冻结需批准） |
| `05-已完成实验配置及结果路径.md` | 所有真实运行批次的全量客观事实账（区分批次运行/校验状态与结论引用状态） | 只追加留痕 |
| `06-失败实验负面结果及原因.md` | 技术故障、低于预登记门槛待复盘项、事后效度降级与放弃路线（带归因状态，关联 `05`） | 只追加留痕 |
| `07-重要决策修改记录.md` | 顶部**决策状态索引表**自动刷新，下方决策正文只追加留痕（已批准同步零二次审批） | 索引只读 + 正文只追加 |
| `08-当前研究进度.md` | **唯一现行状态入口**：台账版本号 `seq`、现行主线/冻结版、作用域冲突、正式可引用与暂缓引用区、待办与待审队列 | 自动生成（只读） |
| `appendices/` | 按项目按需启用的可选专题文档（如版本命名对照表、正式评测协议、独立验收报告） | 可选扩展 |
| `evidence/` | 只读不可变原始工件（`runs/`、`datasets/`、`audits/`），统一使用 `ev://` 或相对路径引用 | 只读归档 |

### 2. 个人项目开发模板包（`personal-dev`）

初始化时传入 `--profile personal-dev`，零改代码切换为轻量软件工程骨架（去掉文献与盲核，保留同一治理内核）：

`00-项目愿景与范围.md` · `01-架构与技术选型.md` · `02-待开发迭代与设计.md` · `03-已完成迭代与测试验证.md` · `04-已知缺陷与避坑录.md` · `05-重要架构决策ADR.md` · `06-当前项目进度.md`（自动生成）。

---

## 核心设计保障

| 核心能力 | 工程与验收保障 |
| --- | --- |
| **唯一权威定序** | 支持 `git_main_authority`（分支提交不可变 `.research-lab/events/*.json`；`lab rebuild` 严格按 `main` 首父合并历史经 `git log`/`git show` 重建，完全隔离未合入分支与工作区脏事件，后合入事件绝不改写既有 `ledger_seq`）与 `mcp_server_authority`（中心 SQLite 单事务原子定序 + 离线 `outbox` ACK 回执）。 |
| **远程强认证与服务端可核验审批** | 远程 Streamable HTTP 默认强制要求有效 Bearer Token（缺省或无效凭据一律返回 `401`，会话绑定已认证角色）。审批凭据由本地 gitignore 保护的服务端密钥（`.research-lab/approval_secret.key`）进行 HMAC-SHA256 签发并绑定 `content_sha256` 与 `grant_scope`；审批复用仅接受服务端已签发记录或可独立 HMAC 验签的凭据（伪造/篡改直接 `403` 拦截），同时保留零二次审批与 TOCTOU `PROPOSAL_STALE` 精确 Diff。 |
| **批次与结论分层级联** | `Batch` 只挂工程状态（运行/校验）；`Claim` 按 5 元组主键独立挂接 6 态引用状态（含 **`暂缓引用`**），更正仅沿 `derived_from` 精准级联派生指标，不连坐无关指标。 |
| **未达门槛中性处理** | 低于预登记门槛只记录中性事实 `低于预登记门槛（待复盘归因）`，严禁脚本自动定性“方法无效”误导写作 Agent。 |
| **按范围/可见性选料的原子导出** | 局部冲突绑定具体 `scope_key`，透明展示在 `08` 顶部，绝不阻塞范围外模块。`lab export` 按范围清单与可见性（默认仅 `public`）从内容寻址库打包并逐项复核 SHA-256、解析校验全部 `ev://` 链接，先在暂存目录完成全量校验，全部通过后再原子发布（校验失败不破坏已有导出目录）。 |
| **不可变证据版本与跨机 >20 MB 补传** | 每个 `ev://<id>` 永久固定到不可变 SHA-256 内容版本（同版本允许从 `local_only` 升级为 `hosted_available`，禁止覆写；内容变动用 `--new-version` 签发 `@v2`/`@vN` 并保留旧引用，支持 `ev://<id>@sha256:<prefix>` 摘要校验）。`lab reconcile --remote <url>` 自动上传 ≤20 MB 证据并登记 >20 MB `local_only` 摘要；`lab evidence push --remote <url>` 经 `PUT /evidence/<id>/upload`（`Expect: 100-continue`）流式补传 >20 MB 原始件，配套流式脱敏、角色隔离、32 KB 分页限流与不可信数据边界标记。 |
| **全记录零额外模型调用** | 工件上报、哈希校验、门槛比对、任务收尾对账、视图渲染与审阅包导出 100% 由确定性脚本完成。 |

---

## 多客户端适配矩阵

> **统一审批原则**：任何 AI Agent 会话均无权直接审批（服务端 `403` 硬拦截）。所有支持 MCP Apps 的客户端在 Agent 会话中均以**只读模式**展示候选决策卡；人工审批统一在本地桌面窗口 `lab review --gui`、终端 `lab review`（本地/远程）、独立 `human_approver` HTTP 通道或 Git PR 中完成。本机回环浏览器窗口（`lab note ui` / `lab review-ui`）仅提供笔记与复盘，**不包含审批功能**。

| 客户端 | 传输协议 | 一键配置 / 插件接入 | 面板查看与人工审批方式 |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup-client antigravity --multi-project --mode full --with-review --out-dir ...`（模块化插件：[核心](plugins/antigravity/research-ledger) / [现场笔记](plugins/antigravity/research-ledger-field-notes) / [研究复盘](plugins/antigravity/research-ledger-review)） | MCP Apps 侧边面板（Agent 会话只读；独立 `human_approver` HTTP 通道可审批）+ 本地桌面 `lab review --gui` / 终端 `lab review` |
| **OpenAI Codex（本地插件 / CLI）** | `stdio` / Streamable HTTP | [本地插件](plugins/codex/README.md)（`plugins/codex/build_local.py`）或 `lab setup-client codex`（`config.toml` + `AGENTS.md`） | 插件支持 MCP Apps 只读查看待审卡；审批走服务端 `403` 防护 + 本地桌面 `lab review --gui` / 终端 `lab review` / Git PR |
| **CodeBuddy Code Web UI** | `stdio` / Streamable HTTP | `lab setup-client codebuddy --mode full --with-review` | MCP Apps 面板（Agent 会话只读查看）+ 本地桌面 `lab review --gui` / 终端 `lab review` |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae`（`.trae/mcp.json`） | 本地桌面 `lab review --gui` / 终端 `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness`（`cordis.patch.yml`） | 本地桌面 `lab review --gui` / 终端 `lab review` / Git PR |
| **Claude Code / Cursor / 通用 MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | 本地桌面 `lab review --gui` / 终端 `lab review` / Git PR |

详细配置步骤、各客户端凭据变量与多项目会话隔离矩阵见 [多客户端接入指南](docs/CLIENT_SETUP.md)。

---

## 快速开始

> 第一次使用？推荐先看 [5 分钟上手教程](docs/TUTORIAL_ZH.md)，按真实一天流程串完主账本与可选现场笔记扩展。

### 1. 安装与 30 秒体验 Demo

```bash
# 安装（Python 3.11+，零外部运行时依赖）
pip install -e .

# 30 秒跑完内置双模板 Demo（科研包 + 个人开发包）
python examples/run_demo.py
```

### 2. 插件接入与建档

安装上面的 Python 包后，按需接入插件：

- **Codex 用户**：按 [Codex 本地插件说明](plugins/codex/README.md) 使用 `plugins/codex/build_local.py` 构建并安装（默认启用 `--multi-project` 多项目模式）；

- **Antigravity 用户**：运行以下命令生成全功能包（已有配置请先备份）：

  ```bash
  lab setup-client antigravity --multi-project --mode full --with-review --lang zh \
    --out-dir ~/.gemini/config/plugins/research-ledger
  ```

两个插件共用三个 Skill 与五份参考文档。MCP 新增 `get_plan`（查询方案）与 `draft_plan`（新建或更新草稿）；CLI 支持 `lab draft-plan`、`lab record-batch`、`lab record-claim`、`lab call` 以及 `lab bind` 多项目管理命令。详见 [参数说明](src/research_ledger/data/templates/references/tools.md) · [示例](src/research_ledger/data/templates/references/examples.md)。

### 3. 初始化自己的项目与日常命令

> 以下初始化示例使用**新空目录**，避免覆盖已有项目的 `README.md` 和 `AGENTS.md`。已有档案请跳过初始化，先用 `lab --root ./my-study status` 核对身份；存量项目请参考 [存量项目迁移指南](docs/MIGRATION.md)。

初始化自己的项目（`--lang zh` 生成中文文档，`--lang en` 生成纯英文文档）：

```bash
# 1. 初始化项目（个人开发项目改用 --profile personal-dev）
lab --root ./my-study init \
  --name "示例评测研究" \
  --objective "在固定预算下评估证据绑定校验机制" \
  --plan "冻结基线 → 主批运行 → 裁决与导出" \
  --profile academic-research \
  --authority git_main_authority \
  --lang zh

# 2. 一键生成隔离的 4 角色凭据与 HMAC 审批签名密钥（均自动写入 .gitignore）
lab --root ./my-study auth init

# 3. 交互式配置向导：一步自选语言版本（zh/en）、可选扩展及目标客户端
lab --root ./my-study setup
# 或通过参数直接生成指定客户端配置（默认 --mode core 仅含核心账本）：
# lab --root ./my-study setup-client codex --transport stdio --lang zh --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang zh --with-notes --with-review

# 4. 人工审批：打开本地桌面审批窗口（推荐）或零端口终端审批面板（支持 --remote）
lab --root ./my-study review --gui
# lab --root ./my-study review

# 5. 任务结束零模型对账（支持本地，或 --remote 跨机自动上传 ≤20MB 并登记 >20MB 摘要）
lab --root ./my-study reconcile
# 跨机自动上报与 >20MB 原始件流式远程补传：
# lab --root ./my-study reconcile --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"
# lab --root ./my-study evidence push <evidence_id> <raw_file> --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"

# 6. 按范围与可见性导出阶段审阅包（默认仅含 public，暂存校验通过后原子发布）
lab --root ./my-study export --out ./review-pack --mode formal --visibility public

# 7. 启动 MCP 服务端（HTTP 默认强制 Bearer Token 认证，需先执行 lab auth init）
research-ledger-mcp --root ./my-study --transport http --host 127.0.0.1 --port 8765
```

---

## 运行全套自动化验收测试

```bash
pip install -e ".[dev]"
python -m pytest -v
```

---

## 开源许可（非商用免费 · 商用需授权）

本项目采用 **PolyForm Noncommercial License 1.0.0**（[LICENSE](LICENSE)）：

- 个人自用、学术科研、教学与非商业用途免费开放；

- **任何商业用途必须另行获得著作权人书面授权。**
