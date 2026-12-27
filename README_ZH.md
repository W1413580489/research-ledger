<div align="center">

# Research Ledger

**面向计算机科研的实验管理与证据追踪工具**

论文表格里的一个数字，来自哪版数据、哪次运行、哪份原始输出？Research Ledger 帮你和 AI 助手在本地记录实验方案、对照组与结果，逐条核对结论的证据和引用条件。

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![PyPI](https://img.shields.io/pypi/v/research-ledger)](https://pypi.org/project/research-ledger/)
[![GitHub Release](https://img.shields.io/github/v/release/W1413580489/research-ledger)](https://github.com/W1413580489/research-ledger/releases/latest)
[![MCP Registry](https://img.shields.io/badge/MCP-Registry-2563EB)](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.W1413580489%2Fresearch-ledger/versions/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981)](LICENSE)

**核心文档**：[English README](README.md) · [5 分钟上手教程](docs/TUTORIAL_ZH.md) · [多客户端接入指南](docs/CLIENT_SETUP.md) · [存量项目迁移指南](docs/MIGRATION.md) · [中英双语术语词典](docs/GLOSSARY.md) · [运行时一致性检查](docs/RUNTIME_AUDIT_ZH.md)

**扩展与插件**：[研究复盘](docs/RESEARCH_REVIEW.md) · [科研现场笔记](docs/FIELD_NOTES.md) · [分组与复用规则](docs/GROUPS.md) · [Codex 本地插件](plugins/codex/README.md) · [Agent 科研工作流](src/research_ledger/data/templates/references/workflow.md)

</div>

<!-- mcp-name: io.github.W1413580489/research-ledger -->

---

## 为什么需要 Research Ledger？

比较两个模型时，基线可能使用旧版测试集，重跑可能只覆盖部分样本。即使指标同名，也要先确认比较条件。

**从实验设计到论文写作，围绕三件事组织研究记录。**

- **支撑论文初稿写作**：每条可引用数字精确绑定到「题池、对照组、指标、证据版本、批次」，严格区分 `可引用（正式口径）`、`受限可引用（必带解释边界）`、`暂缓引用` 与 `未核准`，杜绝误引过期或未核准数字；
- **全链路研究复盘与防踩坑**：自动维护演进时间线，结构化沉淀技术故障、未达预登记门槛的待查项、事后效度降级与放弃路线，避免新接手的 Agent 重复走老路；
- **辅助下一轮实验设计与零复述交接**：新会话打开唯一现行入口 `08-当前研究进度.md`（或 0.5.0 的任务交接摘要），一眼看清当前主线、冻结基线、待裁决冲突与下一步计划；
- **同样适用于个人项目开发**：一键切换 `--profile personal-dev`，用同一套引擎沉淀项目愿景、架构决策（ADR）、迭代测试验证与避坑录。

### 端到端全流程：跑实验 → 自动入账 → 换 Agent 接手

![从方案到人工裁决的五个环节](docs/images/lifecycle-flow-zh.svg)

---

## 快速开始

> 第一次使用？推荐先看 [5 分钟上手教程](docs/TUTORIAL_ZH.md)，按真实一天流程串完主账本与可选扩展。

### 安装与接入

使用 Python 3.11+ 安装 [GitHub 发行版](https://github.com/W1413580489/research-ledger/releases/tag/v0.7.0)。在持久 Python 环境中执行第一行，再任选一条客户端命令。

```bash
python -m pip install -U https://github.com/W1413580489/research-ledger/releases/download/v0.7.0/research_ledger-0.7.0-py3-none-any.whl
lab install codex --lang zh
lab install antigravity --lang zh
```

Codex 和 Antigravity 新装默认 core，需笔记和复盘时追加 --mode full。已有托管安装保留原模式，可用 lab upgrade codex --mode core 切换，Antigravity 替换客户端名即可。旧档案无需迁移。若 AGENTS.md 仍强制读完整时间线或逐项登记普通结果，可对照同模板新档案手动合并：复用一次状态响应核对身份和进度，历史按需查，普通回归保留批次、摘要与证据。保留自定义约束、权限和引用边界。

本次仅在 GitHub 发布。PyPI、uvx 与 MCP Registry 可能仍提供旧版。其他客户端使用已安装环境中的 research-ledger 命令，必要时指定完整路径。

```json
{"mcpServers":{"research-ledger":{"command":"research-ledger","args":[]}}}
```

安装器会备份受管配置并检查插件。Codex 需要可用的 Codex CLI。重启客户端后再建档。[一行安装、升级、卸载与诊断](docs/INSTALL.md) · [正式发布包](https://github.com/W1413580489/research-ledger/releases/latest)

启用多项目服务和研究账本 Skill 后，在项目目录里直接告诉 AI：

> 帮我给当前项目建立科研版账本，项目名叫「草莓病斑识别研究」。

AI 只补问缺少的信息；宿主提供问答卡片时可直接点选，也可以文字回复「在当前目录下新建研究审阅包，绑定当前工作区」。已有档案时，直接说「接续这个工作区的已有账本」。

支持 MCP Apps 的客户端也可打开插件面板，在「研究档案身份证」中选择目录、名称与模板（下图中两个路径相同时，科研档案将存入工作区下的 `研究审阅包`，工程版存入 `项目审阅包`）：

<p align="center"><img src="docs/images/archive-setup-zh.png" width="520" alt="研究档案身份证首次设置，科研版模板，默认绑定工作区"></p>

*Edge 运行插件面板的实际截图，使用模拟宿主和示例数据。宿主原生问答卡片的外观与可用性因客户端而异。*

- **绑定工作区（默认）**：确认后写入 `.research-ledger.json`，换新对话后从原工作区自动接续并核对项目名和 UUID；
- **仅当前会话**：适合临时查看其他项目，不改写工作区关联，已创建的档案仍保存在磁盘；
- **跨会话接手与分组登记**：新会话优先查看 [任务交接摘要](docs/RESEARCH_REVIEW.md#task-handoff)（文本客户端可调用 `review_timeline({"handoff":true})`）；登记新运行前先按计划 [查询和复用分组](docs/GROUPS.md)（新建由服务端分配稳定 ID）；旧批次可在 [历史整理预览](docs/RESEARCH_REVIEW.md#history-preview) 中核对候选并由用户本地确认关联或撤销。

[首次建档和接续教程](docs/TUTORIAL_ZH.md) · [客户端兼容性](docs/CLIENT_SETUP.md#desktop-client-compatibility) · [参数说明](src/research_ledger/data/templates/references/tools.md) · [示例](src/research_ledger/data/templates/references/examples.md)

### CLI 初始化与日常命令

> 以下示例使用**新空目录**，避免覆盖已有项目的 `README.md` 和 `AGENTS.md`。已有档案请先用 `lab --root ./my-study status` 核对身份；存量项目请参考 [存量项目迁移指南](docs/MIGRATION.md)。

<details>
<summary>展开查看完整 7 步 CLI 日常命令（初始化 / 凭据 / 向导 / 审批 / 对账 / 导出 / HTTP 服务）</summary>

```bash
# 1. 初始化项目（个人开发项目改用 --profile personal-dev；英文文档用 --lang en）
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
# 或直接生成指定客户端配置（默认 --mode core 仅含核心账本）：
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

MCP 配套支持 `get_plan` / `draft_plan`；CLI 配套支持 `lab draft-plan`、`lab record-batch`、`lab record-claim`、`lab call` 与 `lab bind`。

</details>

---

## 核心交互面板与可选扩展

> **关于以下扩展**：Codex 与 Antigravity 的 full 安装默认已包含「研究复盘」与「科研现场笔记」；按需启用说明适用于单独配置 `research-ledger-mcp` 或模块化安装插件的用户。本文所有面板截图均使用合成数据。

### 1. 研究复盘工作台（Research Review · 严格只读）

> 独立只读扩展：**不依赖 Field Notes，绝不读取 `notes/`，不修改台账或文档，也不暴露任何审批或写入接口**。

#### 路线演进与实验全景对比（`#roadmap` / `#experiments`）

已批准方案及其明确派生方案进入主线，独立草稿保留在「未关联」中，相关批次均可在「实验全景与横向对比」查看。下图中两批实验已结束，但工件待校验、指标尚未核准，因此不可直接引用：

![研究复盘的实验表格，两次运行都结束，工件待校验，指标未核准](docs/images/experiments-zh.png)

#### 0.5.0 分组时间线与任务交接（`#timeline`）

时间线提供 **项目历程、实验与验收、全部记录** 三种视图。点击 **交接摘要** 查看进展和异常。未标注的历史记录默认逐条展示，用户可以确认或撤销分组关联，原事件和证据保持不变。

| 项目历程（按任务展开与异常计数） | 实验与验收（按验证组核查运行） |
| --- | --- |
| ![项目历程与验证组概览](docs/images/review-050-tasks-zh.png) | ![实验与验收验证组视图](docs/images/review-050-groups-zh.png) |
| **全部记录（按序号历史回放）** | **交接摘要（任务跨度、未决风险与证据入口）** |
| ![全部记录与时间线回放](docs/images/review-050-replay-zh.png) | ![任务交接摘要视图](docs/images/review-050-handoff-zh.png) |

**按需启用**：MCP 服务附加 `--with-review` 或独立启动 `--mode review-only`；本机大窗运行 `lab --root ./my-study review-ui --open`（仅监听 `127.0.0.1`，闲置自动退出）；Antigravity 独立插件见 [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review)。详见 [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md)。

### 2. 候选决策审阅与人工审批隔离

![待审的探索方案，Agent 会话只读](docs/images/workflow-preview-zh.png)

上图是 **Agent 会话中的只读审阅面板**。为防止 Agent 越权自批，默认 `stdio` 与 `agent` Token 会话会隐藏并 `403` 拦截全部审批工具，面板仅用于查看待审卡与变更摘要。人工审批统一通过独立人类通道完成：

- **本地桌面审批与历史整理窗口（推荐）**：运行 `lab --root ./my-study review --gui`（零端口、无浏览器桥接），可在同一窗口处理待审决策与勾选确认/撤销历史分组，处理后回面板刷新即可同步；
- **终端交互面板**：运行 `lab --root ./my-study review`（支持本地或 `--remote <url>` 远程审批）；
- **独立 `human_approver` HTTP 通道 / Git PR**：仅使用独立 `human_approver` 凭据连接 HTTP 服务时，MCP Apps 面板才会解锁操作按钮。

已批准变更自动刷新到 `08` 当前进度页与 `07` 决策索引；核对期间内容若变动，`PROPOSAL_STALE` 会拦截审批并展示精确差异。

### 3. 可选扩展：科研现场笔记（Field Notes · 按需启用）

> **默认不开启**：`research-ledger-mcp` 默认以 `--mode core` 启动；仅当需要跨 AI 随手摘录灵感、反例或论文素材时按需开启。

![现场笔记中的未分类、支持证据、反例与风险等分桶](docs/images/field-notes-preview-zh.png)

- **原文速记 + 零 AI 摘要污染**：只粘贴原文即可保存（未选分桶自动入「未分类」），落盘到 `notes/<分桶>/` 并自动快照 `ledger_seq` 与 Git 分支；服务端硬拒 AI 摘要字段并以 `immutable_sha256` 锁正文。
- **低污染按需加载**：`note_open` 打开后先看分桶与计数，只有点进分桶或搜索才加载历史正文；支持中英双语卡片浏览、原地编辑与安全删桶（非空桶自动迁入「归档」）。
- **严格物理隔离**：`notes/` 绝不进入 `08`、`TIMELINE.md` 与 `lab export --mode formal`，`blind_reviewer` 调用一律 `403`。

**按需启用**：`lab --root ./my-study setup` 交互勾选、附加 `--with-notes` / `--mode notes-only`、本机运行 `lab --root ./my-study note ui --open`，或独立安装 [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes)。详见 [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md)。

---

## 双形态接入与多客户端适配

本仓库同时提供 **本地 `Skill` + Git 工作区模式**（`SKILL.md` + `AGENTS.md` + `lab` CLI + Git 防呆钩子）与 **跨客户端 `MCP` 服务模式**（`research-ledger-mcp`，支持 `stdio` 与 Streamable HTTP），共用一套零外部依赖的 Python 核心引擎。

> **统一审批原则**：任何 AI Agent 会话均无权直接审批（服务端 `403` 硬拦截）。MCP Apps 面板在 Agent 会话中均以只读模式展示；人工审批统一在 `lab review --gui`、终端 `lab review`、独立 `human_approver` HTTP 通道或 Git PR 中完成。本机回环窗口（`lab note ui` / `lab review-ui`）不包含审批功能。

| 客户端 | 传输协议 | 一键配置 / 插件接入 | 面板查看与人工审批方式 |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab install antigravity --uv --lang zh`（进阶/自定义：`lab setup-client antigravity ...`，或模块化插件：[核心](plugins/antigravity/research-ledger) / [现场笔记](plugins/antigravity/research-ledger-field-notes) / [研究复盘](plugins/antigravity/research-ledger-review)） | MCP Apps 侧边面板（Agent 只读；独立 `human_approver` HTTP 可审批）+ `lab review --gui` / `lab review` |
| **OpenAI Codex（本地插件 / CLI）** | `stdio` / Streamable HTTP | `lab install codex --uv --lang zh`（进阶/离线：[本地插件](plugins/codex/README.md) `plugins/codex/build_local.py` 或 `lab setup-client codex`） | 插件支持 MCP Apps 只读查看待审卡；服务端 `403` 防护 + `lab review --gui` / `lab review` / Git PR |
| **WorkBuddy / CodeBuddy** | `stdio` / Streamable HTTP | `lab bundle workbuddy --out ./workbuddy-bundle --lang zh`（生成 `.codebuddy-plugin`、`marketplace.json`、`mcp-config.json` 与 Skill ZIP；CodeBuddy Web UI：`lab setup-client codebuddy --mode full --with-review`） | MCP Apps / 本机回环窗口 + `lab review --gui` / `lab review` |
| **TraeWork / TRAE IDE** | `stdio` / Streamable HTTP | `lab bundle traework --out ./traework-bundle --lang zh`（生成 `.trae-plugin`、`mcp-config.json` 与 Skill ZIP；TRAE IDE：`lab setup-client trae`） | 本机回环窗口 / MCP + `lab review --gui` / `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness`（`cordis.patch.yml`） | `lab review --gui` / `lab review` / Git PR |
| **Claude Code / Cursor / 通用 MCP** | `stdio` / Streamable HTTP | `research-ledger`（见上方 `mcpServers` JSON）或 `lab setup-client claude-code` / `cursor` / `generic` | `lab review --gui` / `lab review` / Git PR |

详细配置、凭据变量与多项目会话隔离矩阵见 [多客户端接入指南](docs/CLIENT_SETUP.md)。

---

## 核心文档结构与双模板对照

### 1. 科研与论文实验模板包（`academic-research`，默认，支持 `--lang zh` / `--lang en`）

每个科研工作区由**不占编号的入口/自动视图 + 固定核心骨架 `00~08` + 可选扩展附录 + 只读原始证据**四层组成：

| 文件 / 目录 | 具体职责与内容 | 文档写入规则 |
| --- | --- | --- |
| `AGENTS.md` | 给 Agent 看的协同规范、读写红线与交接检查清单 | 固定规范 |
| `README.md` | 面向人类与审阅者的导航目录、自动校验链接与证据概览 | 自动生成（只读） |
| `TIMELINE.md` | 按时间线自动串联全项目里程碑、实验批次、负结果与关键转向 | 自动生成（只读） |
| `00-研究计划.md` | 立项路线、里程碑规划与后续范围修订 | 只追加留痕（改现行指针需批准） |
| `01-核心研究目的.md` | 核心研究问题、假设演进与实验结论的解释边界 | 只追加留痕（改现行指针需批准） |
| `02-相关文献.md` | 文献线索、基线方法对照与论文引用溯源 | 自由编辑 |
| `03-数据集来源及预处理.md` | 正式题单、纳入/排除规则、冻结 SHA-256 指纹与隔离边界 | 只追加留痕（切换正式版需批准） |
| `04-待开展实验及具体设计.md` | 拆分为**草稿区**（自由迭代）与**已定稿区**（含预登记门槛，改版只能分叉新版本） | 分区管理（定稿冻结需批准） |
| `05-已完成实验配置及结果路径.md` | 所有真实运行批次的全量客观事实账（区分工程状态与引用状态） | 只追加留痕 |
| `06-失败实验负面结果及原因.md` | 技术故障、低于预登记门槛待复盘项、事后效度降级与放弃路线 | 只追加留痕 |
| `07-重要决策修改记录.md` | 顶部**决策状态索引表**自动刷新，下方决策正文只追加留痕 | 索引只读 + 正文只追加 |
| `08-当前研究进度.md` | **唯一现行状态入口**：`seq`、现行主线/冻结版、局部冲突、可引用与暂缓引用区、待审队列 | 自动生成（只读） |
| `appendices/` | 按项目按需启用的可选专题文档（命名对照表、正式评测协议、独立验收报告） | 可选扩展 |
| `evidence/` | 只读不可变原始工件（`runs/`、`datasets/`、`audits/`），统一使用 `ev://` 或相对路径引用 | 只读归档 |

### 2. 个人项目开发模板包（`personal-dev`）与工程验证记录

初始化时传入 `--profile personal-dev`，零改代码切换为轻量软件工程骨架（去掉文献与盲核，保留同一治理内核）：

`00-项目愿景与范围.md` · `01-架构与技术选型.md` · `02-待开发迭代与设计.md` · `03-已完成迭代与测试验证.md` · `04-已知缺陷与避坑录.md` · `05-重要架构决策ADR.md` · `06-当前项目进度.md`（自动生成）。

- **工程验证登记**：每次运行用 record_batch 或 lab reconcile 保存批次、结果摘要和证据，含失败与中断。需要单列的重要结论用 record_claim。
- **验证范围标注**：批次 `summary` 可附 `validation_scope`（多选：`automated`、`simulated`、`real_client`、`real_device`、`production`、`manual`）与 `validation_note`（覆盖范围与未测条件），两者不参与参数比较，也不代替工件校验或发布许可（缺失显示“未标注”）。旧工程档案升级后在已核对身份的账本运行 `lab render` 即可刷新 `06`。

---

## 系统架构与核心设计保障

![Codex、Antigravity 和 CLI 访问同一档案及其进度、复盘与提案](docs/images/architecture-overview-zh.svg)

| 核心能力 | 工程与验收保障 |
| --- | --- |
| **唯一权威定序** | 支持 `git_main_authority`（严格按 `main` 首父合并历史重建，隔离未合入分支与工作区脏事件，不改写既有 `ledger_seq`）与 `mcp_server_authority`（中心 SQLite 单事务原子定序 + 离线 `outbox` ACK）。 |
| **强认证与可核验审批** | 远程 Streamable HTTP 默认强制 Bearer Token（缺省/无效返回 `401`）；审批凭据经本地 gitignore 密钥 HMAC-SHA256 签发并绑定 `content_sha256` 与 `grant_scope`，伪造直接 `403`，支持零二次审批与 `PROPOSAL_STALE` 精确 Diff。 |
| **批次与结论分层级联** | `Batch` 只挂工程状态（运行/校验），`Claim` 按 5 元组主键独立挂接 6 态引用状态（含 **`暂缓引用`**），更正仅沿 `derived_from` 精准级联，不连坐无关指标。 |
| **未达门槛中性处理** | 低于预登记门槛只记录中性事实 `低于预登记门槛（待复盘归因）`，绝不自动定性“方法无效”误导写作 Agent。 |
| **按范围/可见性原子导出** | 局部冲突绑定 `scope_key` 展示在 `08` 顶部，不阻塞范围外模块；`lab export` 默认仅导出 `public`，在暂存目录完成 SHA-256 与 `ev://` 全量校验后再原子发布。 |
| **不可变证据与跨机 >20 MB 补传** | `ev://<id>` 永久绑定不可变 SHA-256 版本（变更用 `--new-version` 签发 `@vN`）；`lab reconcile --remote` 自动上传 ≤20 MB 证据，`lab evidence push` 流式补传 >20 MB 原始件，配套脱敏、角色隔离与 32 KB 分页限流。 |
| **全记录零额外模型调用** | 工件上报、哈希校验、门槛比对、对账、视图渲染与审阅包导出 100% 由确定性脚本完成。 |

---

## 0.7.0 · 轻量接续与工程进度

- 日常交接可用 get_current_status(view="brief")。一次响应即可核对项目身份、进度和讨论。同类已结束批次显示总数和最近编号，异常单列。默认 full 保留原顺序，compact 保留所有编号。
- Codex 和 Antigravity 新装默认 core，笔记和复盘可用 --mode full 启用。托管升级沿用原模式，已有档案规则保持原样。
- 工程任务展示最近验证说明，工件待校验与人工审批分开。普通回归保留批次、摘要和证据，关键结论单列。测试通过不授权发布。
- 支持按需核查运行参数与证据变化，安装 Git 钩子时保护已有脚本。新增 TraeWork 和 WorkBuddy / CodeBuddy 自上传包生成入口。

## `0.6.1` 更新说明

- **离线同步降级留痕与越权防线闭环**：`submit_outbox_event` 强制绑定认证角色 `actor`；普通角色上报的 `verified` 批次自动降级为 `pending_verify` 并留存 `client_claimed_verification_status`（不卡死离线队列）；`claim_recorded` 强制落库 `unapproved`；`failure_recorded` 在 `agent` 角色下强制 `uninvestigated`。
- **证据引用归一化与存在性核验**：MCP `record_claim` 兼容 `ev://id`、裸 `id@sha256:...` 与 `id@vN` 写法并拦截未登记的幻觉证据；晋升 `citable` / `citable_restricted` 终门对已登记证据档案核验真实证据关联。
- **非阻断口径漂移标红 + 晋升严卡**：正式方案下 `record_batch` / `record_claim` 不阻断探索与入账，自动标记 `drift_flags`（数据集/协议偏离或缺失、计划外指标）并在 `08` 表格轻提示；人工晋升无限制 `citable` 时阻断未决漂移（可先批版本切换，或改用 `citable_restricted` 写明边界）。
- **`lab reconcile` 零子进程轻量环境快照**：本地与远程对账自动无子进程读取 OS、Python/`.venv/*.dist-info`、根 lockfile SHA-256 与 `.git/HEAD`，内容寻址去重存入 `.research-lab/environments/` 并在批次 `summary.environment_snapshot` 挂接紧凑摘要。
- **`lab export` 审稿人交付三件套**：导出审阅包自动附带离线静态校验脚本 `verify.py`（强制 `python3 -I verify.py` 隔离校验）、透明缺口清单 `missing-information.md` 与轻量 `ro-crate-metadata.json`（RO-Crate 1.1），全部纳入 `REVIEW_PACK_MANIFEST.json` 哈希清单。

---

## 运行全套自动化验收测试

```bash
pip install -e ".[dev]"
python -m pytest -v
```

---

## 许可证

自 0.6.0 起采用 [MIT 许可证](LICENSE)。
