<div align="center">

# Research Ledger

**面向计算机科研的实验管理与证据追踪工具**

论文表格里的一个数字，来自哪版数据、哪次运行、哪份原始输出？Research Ledger 帮你和 AI 助手在本地记录实验方案、对照组与结果，逐条核对结论的证据和引用条件。

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![GitHub Release](https://img.shields.io/github/v/release/W1413580489/research-ledger)](https://github.com/W1413580489/research-ledger/releases/latest)
[![PyPI](https://img.shields.io/pypi/v/research-ledger)](https://pypi.org/project/research-ledger/)
[![MCP Registry](https://img.shields.io/badge/MCP-Registry-2563EB)](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.W1413580489%2Fresearch-ledger/versions/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981)](LICENSE)

**核心文档**：[在线官网](https://w1413580489.github.io/research-ledger/) · [English README](README.md) · [5 分钟上手教程](docs/TUTORIAL_ZH.md) · [完整科研实践](docs/RESEARCH_WALKTHROUGH_ZH.md) · [设计理念与演进](docs/DESIGN_PHILOSOPHY_ZH.md) · [工程验证与基准](docs/BENCHMARKS_ZH.md) · [安装与诊断](docs/INSTALL.md)

**扩展与进阶**：[多客户端接入](docs/CLIENT_SETUP.md) · [存量项目迁移](docs/MIGRATION.md) · [双语术语词典](docs/GLOSSARY.md) · [研究复盘](docs/RESEARCH_REVIEW.md) · [科研现场笔记](docs/FIELD_NOTES.md) · [分组与复用](docs/GROUPS.md) · [运行时一致性检查](docs/RUNTIME_AUDIT_ZH.md) · [Agent 工作流](src/research_ledger/data/templates/references/workflow.md)

</div>

<!-- mcp-name: io.github.W1413580489/research-ledger -->

---

## 为什么需要 Research Ledger？

比较两个模型时，基线可能使用旧版测试集，重跑可能只覆盖部分样本。即使指标同名，也要先确认比较条件。

- **结论可追溯**：从论文数字回查对应批次、对照、指标、证据版本和引用限制，区分 `可引用`、`受限可引用`、`暂缓引用` 与 `未核准`。
- **研究低复述接续**：换会话或换 Agent 时，通过现行进度视图、讨论记录与冲突列表快速接手，历史明细按需展开。
- **工程验证同样适用**：用 `--profile personal-dev` 在同一套引擎下区分运行结果、工件校验与需要人工决定的事项。

![从方案到人工裁决的五个环节](docs/images/lifecycle-flow-zh.svg)

| 我想了解…… | 推荐阅读 |
| --- | --- |
| 如何快速安装并跑通最短闭环 | [5 分钟上手教程](docs/TUTORIAL_ZH.md) |
| 如何在完整跨会话科研项目中使用 | [完整科研实践教程](docs/RESEARCH_WALKTHROUGH_ZH.md) · [零 GPU 可运行示例](examples/research-walkthrough/README_ZH.md) |
| 相比直接用 AI 维护 Markdown 有何差异 | [设计理念与演进脉络](docs/DESIGN_PHILOSOPHY_ZH.md) |
| 有哪些可公开复现的工程基准与已知局限 | [工程验证与离线性能基准](docs/BENCHMARKS_ZH.md) |

---

## 快速开始

> 第一次使用？推荐先看 [5 分钟上手教程](docs/TUTORIAL_ZH.md)，按真实流程串完核心账本与可选扩展。

### 第 1 步：安装与接入客户端

**[下载 GitHub 最新正式版](https://github.com/W1413580489/research-ledger/releases/latest)**

使用 Python 3.11 或更高版本。以下命令直接从 GitHub 安装 **0.8.0**，无需先从 PyPI 安装。

```bash
python -m pip install -U https://github.com/W1413580489/research-ledger/releases/download/v0.8.0/research_ledger-0.8.0-py3-none-any.whl
```

运行 `lab version`，确认版本为 `0.8.0`，然后**只执行所用客户端对应的命令**。

**Codex**

```bash
lab install codex --lang zh
```

**Antigravity**

```bash
lab install antigravity --lang zh
```

> 新装默认使用核心模式。需要现场笔记和研究复盘时，在客户端安装命令末尾加 `--mode full`。安装后重启客户端。详见[安装与升级](docs/INSTALL.md)。

<details>
<summary>其他 MCP 客户端配置 / 从旧版升级说明</summary>

**其他通用 MCP 客户端（Claude Code / Cursor / TRAE 等）**

- 完整模式：
  ```json
  {"mcpServers":{"research-ledger":{"command":"research-ledger","args":[]}}}
  ```
- 仅核心模式：将 `command` 改为 `research-ledger-mcp`，`args` 改为 `["--multi-project", "--mode", "core"]`。

**从旧版升级**

- 已有托管安装升级时会保留原模式；如需切换到轻量核心模式，可执行 `lab upgrade codex --mode core`（Antigravity 将 `codex` 替换为 `antigravity`）。
- **旧档案无需迁移**。若旧档案的 `AGENTS.md` 仍要求强制读取完整时间线或逐项登记普通回归指标，可对照同模板新建档案手动合并：复用一次状态响应核对身份与进度、历史按需查询、普通回归保留批次/摘要/证据，同时保留自定义约束、权限与引用边界。

</details>

### 第 2 步：建档或接续项目

启用多项目 MCP 服务和研究账本 Skill 后，在项目目录中直接对 AI 说：

> 帮我给当前项目建立科研版账本，项目名叫「草莓病斑识别研究」。

AI 只会补问缺少的信息；支持原生问答卡片的宿主可直接点选，也可以文字回复「在当前目录下新建研究审阅包，绑定当前工作区」。已有档案时，直接说「接续这个工作区的已有账本」。

在支持 MCP Apps 的客户端中，也可以打开插件面板，通过 **「研究档案身份证」** 选择目录、名称与模板（下图中两个路径相同时，科研版会自动存入 `研究审阅包`，工程版存入 `项目审阅包`）：

<p align="center"><img src="docs/images/archive-setup-zh.png" width="520" alt="研究档案身份证首次设置，科研版模板，默认绑定工作区"></p>

*Edge 运行插件面板的实际截图，使用模拟宿主与示例数据。宿主原生问答卡片的外观与可用性因客户端而异。*

- **绑定工作区（默认）**：确认后写入 `.research-ledger.json`，换新对话时自动从原工作区接续并核对项目名和 UUID。
- **仅当前会话**：适合临时查看其他项目，不改写工作区关联，已创建的档案仍保留在磁盘。
- **跨会话接手与分组**：长历史项目可优先查看 [任务交接摘要](docs/RESEARCH_REVIEW.md#task-handoff)（`review_timeline({"handoff":true})`）；登记新运行前按需通过 `get_plan(include_groups=true)` [查询并复用分组](docs/GROUPS.md)；历史整理可在 [历史整理预览](docs/RESEARCH_REVIEW.md#history-preview) 中核对候选并由用户本地确认。

[首次建档与接续](docs/TUTORIAL_ZH.md) · [客户端兼容性](docs/CLIENT_SETUP.md#desktop-client-compatibility) · [参数说明](src/research_ledger/data/templates/references/tools.md) · [JSON 示例](src/research_ledger/data/templates/references/examples.md)

### 第 3 步：CLI 初始化与日常命令

> 以下初始化命令请在**新空目录**中执行，避免覆盖已有项目的 `README.md` 和 `AGENTS.md`。已有档案先运行 `lab --root ./my-study status` 核对身份；存量项目请见 [存量项目迁移指南](docs/MIGRATION.md)。

<details>
<summary>展开查看完整 CLI 日常命令（初始化 / 凭据 / 向导 / 审批 / 对账 / 一致性检查 / 导出 / HTTP 服务）</summary>

```bash
# 1. 初始化项目（个人开发项目改用 --profile personal-dev；英文文档用 --lang en）
lab --root ./my-study init \
  --name "示例评测研究" \
  --objective "在固定预算下评估证据绑定校验机制" \
  --plan "冻结基线 → 主批运行 → 裁决与导出" \
  --profile academic-research \
  --authority git_main_authority \
  --lang zh

# 2. 一键生成隔离的 4 角色凭据与 HMAC 审批签名密钥（自动写入 .gitignore）
lab --root ./my-study auth init

# 3. 交互式配置向导：自选语言、可选扩展与目标客户端
lab --root ./my-study setup
# 或直接生成配置（默认 --mode core）：
# lab --root ./my-study setup-client codex --transport stdio --lang zh --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang zh --with-notes --with-review

# 4. 人工审批：打开本地桌面审批窗口（推荐）或终端审批面板（支持 --remote）
lab --root ./my-study review --gui
# lab --root ./my-study review

# 5. 任务结束零模型对账（支持本地或 --remote 跨机上报）
lab --root ./my-study reconcile
# lab --root ./my-study reconcile --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"
# lab --root ./my-study evidence push <evidence_id> <raw_file> --remote http://127.0.0.1:8765/mcp --token "$RESEARCH_LEDGER_TOKEN"

# 6. 可选离线一致性检查（核对方案、清单与运行观测）
lab --root ./my-study --expect-project <UUID> lint --run-dir evidence/runs/trial-01

# 7. 按范围与可见性导出审阅包（默认仅含 public，暂存校验通过后原子发布）
lab --root ./my-study export --out ./review-pack --mode formal --visibility public

# 8. 启动 HTTP MCP 服务（默认强制 Bearer Token 认证，需先执行 lab auth init）
research-ledger-mcp --root ./my-study --transport http --host 127.0.0.1 --port 8765
```

MCP 配套支持 `get_plan` / `draft_plan`；CLI 配套支持 `lab draft-plan`、`lab record-batch`、`lab record-claim`、`lab call` 与 `lab bind`。

</details>

---

## 0.8.0 · 分页查询与批次读回

- **默认轻量核心接入**：Codex 与 Antigravity 新装默认 `--mode core`，笔记与复盘按需开启，降低默认上下文负担。
- **按需读取**：同类批次用 `brief`，长历史查最近十批用 `get_current_status(view="window")`，查异常加 `attention_only=true`。全量核对用默认 `full`，保留全部编号也可用 `compact`。
- **证据与对账**：`list_evidence(view="summary")` 分页列出编号与哈希。指定本地公开批次可用 `lab reconcile --readback BATCH_ID` 入账并读回。详见[使用边界](docs/READBACK.md)。
- **运行时一致性检查（`lab lint`）**：可选在运行代码里落盘参数与环境观测，再离线核对「方案 vs 申报 vs 实测」，详见 [运行时一致性检查](docs/RUNTIME_AUDIT_ZH.md)。
- **清晰分层的工程进度视图**：`personal-dev` 模板的 `06` 视图将运行结果、工件校验状态与待审决策分列呈现。

![四次同类运行与一次中断在三种视图中的展示差异](docs/images/progress-views-zh.svg)

*上图省略指纹等字段，完整状态与字段含义见 [双语术语词典](docs/GLOSSARY.md)。*

### 离线工程基准

| 指标 | 基准结果 |
|---|---:|
| 中文科研规则与主技能（v0.6.1 → v0.8.0） | 2,581 → 1,145 Token（减少 55.64%） |
| 九个预设场景的交接总量（v0.7.0 原路径 → v0.8.0 优化路径） | 219,900 → 130,895 Token（减少 40.48%） |
| 同一组场景的 CLI 调用 | 135 → 119 次（减少 11.85%） |
| 预定关键字段与目标证据哈希一致 | 9/9 个场景 |

脚本按场景选择读取方式。仅升级并沿用旧命令时，总 Token 降幅为 1.51%。这些离线计数不能预测实际 API 费用或科研质量。日常使用无需安装基准工具。查看[完整报告与复测数据](docs/BENCHMARKS_ZH.md)。

---

## 核心交互面板与可选扩展

> **关于扩展**：Codex 与 Antigravity 的 `--mode full` 安装默认包含「研究复盘」与「科研现场笔记」；默认 `--mode core` 或独立配置 `research-ledger-mcp` 时可按需开启。以下面板截图均使用合成数据。

### 1. 研究复盘工作台（Research Review · 严格只读）

> 独立只读扩展：**不依赖 Field Notes，绝不读取 `notes/`，不修改台账或文档，也不暴露任何审批或写入接口**。

在时间线按任务和验证组查看运行记录，或打开交接摘要定位异常。示例中有一次中断，工件待校验数量与需要审批的事项分别统计：

![真实研究复盘界面，按任务查看独立运行、工件校验和中断情况](docs/images/review-tasks-zh.png)

**按需启用**：MCP 附加 `--with-review` 或独立运行 `--mode review-only`；本机大窗运行 `lab --root ./my-study review-ui --open`（仅监听 `127.0.0.1`，闲置自动退出）；Antigravity 独立插件见 [plugins/antigravity/research-ledger-review](plugins/antigravity/research-ledger-review)。详见 [docs/RESEARCH_REVIEW.md](docs/RESEARCH_REVIEW.md)。

### 2. 候选决策审阅与人工审批隔离

![待审的探索方案，Agent 会话只读](docs/images/workflow-preview-zh.png)

上图为 **Agent 会话中的只读审阅面板**。为防止 Agent 越权自批，默认 `stdio` 与 `agent` Token 会话会隐藏并 `403` 拦截全部审批工具，面板仅用于查看待审卡与变更摘要。人工审批统一通过独立人类通道完成：

- **本地桌面审批与历史整理窗口（推荐）**：运行 `lab --root ./my-study review --gui`（零端口、无浏览器桥接），在同一窗口处理待审决策与历史分组确认/撤销；
- **终端交互面板**：运行 `lab --root ./my-study review`（支持本地或 `--remote <url>`）；
- **独立 `human_approver` HTTP 通道 / Git PR**：仅使用独立 `human_approver` 凭据连接 HTTP 服务时，MCP Apps 面板才会解锁操作按钮。

已批准变更自动刷新到 `08` 当前进度页与 `07` 决策索引；核对期间内容若变动，`PROPOSAL_STALE` 会拦截审批并展示精确差异。

### 3. 科研现场笔记（Field Notes · 按需启用）

> **默认不开启**：仅当需要跨 AI 随手摘录灵感、反例或论文素材时按需开启。

![现场笔记中的未分类、支持证据、反例与风险等分桶](docs/images/field-notes-preview-zh.png)

- **原文速记 + 零 AI 摘要污染**：粘贴原文即可落盘到 `notes/<分桶>/` 并快照 `ledger_seq` 与 Git 分支；服务端硬拒 AI 摘要字段，以 `immutable_sha256` 锁定正文。
- **低污染按需加载**：`note_open` 先展示分桶与计数，点击分桶或搜索才加载正文；支持中英双语浏览、原地编辑与安全删桶（非空桶自动迁入「归档」）。
- **严格物理隔离**：`notes/` 绝不进入 `08`、`TIMELINE.md` 与 `lab export --mode formal`，`blind_reviewer` 调用一律 `403`。

**按需启用**：`lab --root ./my-study setup` 交互勾选、附加 `--with-notes` / `--mode notes-only`、运行 `lab --root ./my-study note ui --open`，或安装 [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes)。详见 [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md)。

---

## 多客户端适配矩阵

本仓库同时提供 **本地 `Skill` + Git 工作区模式**（`SKILL.md` + `AGENTS.md` + `lab` CLI + Git 防呆钩子）与 **跨客户端 `MCP` 服务模式**（`research-ledger-mcp`，支持 `stdio` 与 Streamable HTTP），共用同一套零外部依赖的 Python 核心引擎。

> **统一审批原则**：任何 AI Agent 会话均无权直接审批（服务端 `403` 硬拦截）。MCP Apps 面板在 Agent 会话中均以只读模式展示；人工审批统一在 `lab review --gui`、终端 `lab review`、独立 `human_approver` HTTP 通道或 Git PR 中完成。本机回环窗口（`lab note ui` / `lab review-ui`）不包含审批功能。

| 客户端 | 传输协议 | 接入方式 | 面板查看与人工审批方式 |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab install antigravity --lang zh`（自定义：`lab setup-client antigravity ...`，或模块化插件：[核心](plugins/antigravity/research-ledger) / [现场笔记](plugins/antigravity/research-ledger-field-notes) / [研究复盘](plugins/antigravity/research-ledger-review)） | MCP Apps 侧边面板（Agent 只读；独立 `human_approver` HTTP 可审批）+ `lab review --gui` / `lab review` |
| **OpenAI Codex（本地插件 / CLI）** | `stdio` / Streamable HTTP | `lab install codex --lang zh`（离线/自定义：[本地插件](plugins/codex/README.md) `plugins/codex/build_local.py` 或 `lab setup-client codex`） | 插件支持 MCP Apps 只读查看待审卡；服务端 `403` 防护 + `lab review --gui` / `lab review` / Git PR |
| **WorkBuddy / CodeBuddy** | `stdio` / Streamable HTTP | `lab bundle workbuddy --out ./workbuddy-bundle --lang zh`（CodeBuddy Web UI：`lab setup-client codebuddy --mode full --with-review`） | MCP Apps / 本机回环窗口 + `lab review --gui` / `lab review` |
| **TraeWork / TRAE IDE** | `stdio` / Streamable HTTP | `lab bundle traework --out ./traework-bundle --lang zh`（TRAE IDE：`lab setup-client trae`） | 本机回环窗口 / MCP + `lab review --gui` / `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness`（`cordis.patch.yml`） | `lab review --gui` / `lab review` / Git PR |
| **Claude Code / Cursor / 通用 MCP** | `stdio` / Streamable HTTP | 上方 `mcpServers` JSON 或 `lab setup-client claude-code` / `cursor` / `generic` | `lab review --gui` / `lab review` / Git PR |

详细配置、凭据变量与多项目会话隔离矩阵见 [多客户端接入指南](docs/CLIENT_SETUP.md)。

---

## 双模板文档结构

### 1. 科研与论文实验模板包（`academic-research`，默认，支持 `--lang zh` / `--lang en`）

每个科研工作区由**入口与自动视图 + 固定核心骨架 `00~08` + 可选扩展附录 + 只读原始证据**四层组成：

| 文件 / 目录 | 职责与内容 | 写入规则 |
| --- | --- | --- |
| `AGENTS.md` | Agent 协同规范、读写红线与交接清单 | 固定规范 |
| `README.md` | 面向人类与审阅者的导航目录、校验链接与证据概览 | 自动生成（只读） |
| `TIMELINE.md` | 按时间线自动串联全项目里程碑、实验批次、负结果与关键转向 | 自动生成（只读） |
| `00-研究计划.md` | 立项路线、里程碑规划与后续范围修订 | 只追加留痕（改现行指针需批准） |
| `01-核心研究目的.md` | 核心研究问题、假设演进与实验结论的解释边界 | 只追加留痕（改现行指针需批准） |
| `02-相关文献.md` | 文献线索、基线方法对照与论文引用溯源 | 自由编辑 |
| `03-数据集来源及预处理.md` | 正式题单、纳入/排除规则、冻结 SHA-256 指纹与隔离边界 | 只追加留痕（切换正式版需批准） |
| `04-待开展实验及具体设计.md` | 拆分为**草稿区**（自由迭代）与**已定稿区**（含预登记门槛，改版只能分叉） | 分区管理（定稿冻结需批准） |
| `05-已完成实验配置及结果路径.md` | 所有真实运行批次的客观事实账（区分工程状态与引用状态） | 只追加留痕 |
| `06-失败实验负面结果及原因.md` | 技术故障、低于预登记门槛待复盘项、事后效度降级与放弃路线 | 只追加留痕 |
| `07-重要决策修改记录.md` | 顶部**决策状态索引表**自动刷新，下方决策正文只追加留痕 | 索引只读 + 正文只追加 |
| `08-当前研究进度.md` | **唯一现行状态入口**：`seq`、现行主线/冻结版、局部冲突、可引用与暂缓引用区、待审队列 | 自动生成（只读） |
| `appendices/` | 按项目按需启用的专题文档（命名对照表、评测协议、独立验收报告） | 可选扩展 |
| `evidence/` | 只读不可变原始工件（`runs/`、`datasets/`、`audits/`），统一使用 `ev://` 或相对路径 | 只读归档 |

### 2. 个人项目开发模板包（`personal-dev`）与工程验证记录

初始化时传入 `--profile personal-dev`，零改代码切换为轻量软件工程骨架（去掉文献与盲核，共用同一治理内核）：

`00-项目愿景与范围.md` · `01-架构与技术选型.md` · `02-待开发迭代与设计.md` · `03-已完成迭代与测试验证.md` · `04-已知缺陷与避坑录.md` · `05-重要架构决策ADR.md` · `06-当前项目进度.md`（自动生成）。

- **工程验证登记**：每次运行用 `record_batch` 或 `lab reconcile` 保存批次、结果摘要和证据（含失败与中断）；需要单列的重要结论再调用 `record_claim`。
- **验证范围标注**：批次 `summary` 可附 `validation_scope`（多选：`automated`、`simulated`、`real_client`、`real_device`、`production`、`manual`）与 `validation_note`（覆盖范围与未测条件），两者不参与参数比较，也不代替工件校验或发布许可（缺失显示“未标注”）。旧工程档案升级后，在已核对身份的账本运行 `lab render` 即可刷新 `06`。

以下是程序生成的 `06` 进度文档节选（演示数据）：9 次运行中 8 次结束，全部 9 次均待校验工件，无待审提案。

![工程进度文档节选](docs/images/engineering-zh.png)

---

## 系统架构与核心设计保障

![核心账本、独立笔记、只读复盘与运行时核查](docs/images/architecture-overview-zh.svg)

| 核心能力 | 工程与验收保障 |
| --- | --- |
| **唯一权威定序** | 支持 `git_main_authority`（严格按 `main` 首父合并历史重建，隔离未合入分支与工作区脏事件，不改写既有 `ledger_seq`）与 `mcp_server_authority`（中心 SQLite 单事务原子定序 + 离线 `outbox` ACK）。 |
| **强认证与可核验审批** | 远程 Streamable HTTP 默认强制 Bearer Token（缺省/无效返回 `401`）；审批凭据经本地 gitignore 密钥 HMAC-SHA256 签发并绑定 `content_sha256` 与 `grant_scope`，伪造直接 `403`，支持零二次审批与 `PROPOSAL_STALE` 精确 Diff。 |
| **批次与结论分层级联** | `Batch` 只挂工程状态（运行/校验），`Claim` 按 5 元组主键独立挂接 6 态引用状态（含**暂缓引用**），更正仅沿 `derived_from` 精准级联，不连坐无关指标。 |
| **未达门槛中性处理** | 低于预登记门槛只记录中性事实 `低于预登记门槛（待复盘归因）`，绝不自动定性“方法无效”误导写作 Agent。 |
| **按范围/可见性原子导出** | 局部冲突绑定 `scope_key` 展示在 `08` 顶部，不阻塞范围外模块；`lab export` 默认仅导出 `public`，在暂存目录完成 SHA-256 与 `ev://` 全量校验后再原子发布。 |
| **不可变证据与跨机 >20 MB 补传** | `ev://<id>` 永久绑定不可变 SHA-256 版本（变更用 `--new-version` 签发 `@vN`）；`lab reconcile --remote` 自动上传 ≤20 MB 证据，`lab evidence push` 流式补传 >20 MB 原始件，配套脱敏、角色隔离与 32 KB 分页限流。 |
| **全记录零额外模型调用** | 工件上报、哈希校验、门槛比对、对账、视图渲染与审阅包导出 100% 由确定性脚本完成。 |

---

## 版本说明、验收测试与许可证

- **版本说明**：[0.8.0 分页查询与批次读回](https://github.com/W1413580489/research-ledger/releases/tag/v0.8.0) · [历史版本](https://github.com/W1413580489/research-ledger/releases)
- **自动化验收测试**：
  ```bash
  pip install -e ".[dev]"
  python -m pytest -v
  ```
- **许可证**：自 0.6.0 起采用 [MIT 许可证](LICENSE)。
