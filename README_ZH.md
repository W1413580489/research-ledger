<div align="center">

# Research Ledger

**多 Agent 科研实验记录与项目协同记忆库（Skill + MCP）**

让不同 AI 助手与客户端共享同一份可核验的实验账本与最新进度，彻底告别手动复制转发。

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[English README](README.md) · [5 分钟上手教程](docs/TUTORIAL_ZH.md) · [多客户端接入指南](docs/CLIENT_SETUP.md) · [可选扩展：科研现场笔记](docs/FIELD_NOTES.md) · [中英双语术语词典](docs/GLOSSARY.md) · [存量项目迁移指南](docs/MIGRATION.md)

[Codex 本地插件](plugins/codex/README.md) · [研究复盘](docs/RESEARCH_REVIEW.md) · [Agent 科研工作流](src/research_ledger/data/templates/references/workflow.md)

</div>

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

## 双形态接入（内置 Skill + MCP）

本仓库同时提供**本地 `Skill`** 与 **跨客户端 `MCP` 服务**两种即插即用的协同方式，底层共用一套零外部依赖的 Python 核心引擎：
- **本地 `Skill` + Git 工作区模式（`SKILL.md` + `AGENTS.md` + `lab` CLI + Git 防呆钩子）**：适合已经在同一本地工作区或 Git 仓库内进行多 Agent 协同的用户；
- **跨客户端 `MCP` 服务模式（`research-ledger-mcp`，支持 `stdio` 与 Streamable HTTP）**：适合在 **Antigravity、Codex CLI、TRAE、WorkBuddy、DeepSeek Harness、Claude Code、Cursor** 等不同客户端之间、甚至跨多台电脑协作且没有共享目录的场景。

**0.4.0 多项目接续**：首次打开插件面板时，通过「研究档案身份证」选择已有档案，或用空目录、项目名和模板建档。可选「仅本次窗口」「仅当前会话」（需客户端提供会话标识）或「绑定工作区」。工作区经用户确认后，换对话时 Agent 可通过 `binding_resume` 核对锚点并接续。

## 系统架构总览

![Codex、Antigravity 和 CLI 访问同一档案及其进度、复盘与提案](docs/images/architecture-overview-zh.svg)

## 候选决策审阅与自动进度页示例

**1. 待审候选决策卡（`pending`）与自动生成的 `08` 当前进度页**

![待审的探索方案，Agent 会话只读](docs/images/workflow-preview-zh.png)

**2. 候选决策卡的状态与权限**

上图是 Agent 只读会话中的待审卡。人可以批准、暂缓或丢弃提案。已批准的变更会反映在 `08` 当前进度页。若待审内容已更新，`PROPOSAL_STALE` 会提示重新核对差异；越权审批会返回 `403`。

> Codex 本地插件与 Antigravity 全功能包均包含现场笔记和研究复盘。下文的按需启用说明适用于单独配置 MCP 服务的用户。本页面板截图使用合成数据。

## 可选扩展一：科研现场笔记（Field Notes · 按需启用）

> **默认不开启，按需选用**：`research-ledger-mcp` 默认以 **`--mode core`** 启动，仅加载核心科研账本工具与审批面板；只有当你确实需要跨 AI 随手记录灵感/反例/论文素材时，再按需开启 **Field Notes** 扩展。

![现场笔记中的未分类、支持证据、反例与风险等分桶](docs/images/field-notes-preview-zh.png)

- **只粘贴原文即可保存。** 未选分桶时保存到「未分类」。用 `note_open` 打开面板，点击「查看」先看分桶和数量，点进分桶或搜索才读取历史正文。
- **零 AI 摘要污染 + 正文不可变锁**：只原字保存你选中的那几句摘录与简短意图，自动落盘到可自定义物理分桶（`notes/<分桶>/`）并自动快照当前 `ledger_seq` 与 Git 分支；服务端硬拒 AI 摘要/解读字段，并以 `immutable_sha256` 锁定正文防篡改。
- **中英双语卡片式交互（`--lang zh` / `--lang en`）**：简洁双栏速记页（保存后自动完整复位），查看页顶部仅保留搜索，分桶与内容均采用卡片式点击浏览，支持卡片原地编辑、非空删桶弹窗确认（内容自动迁入「归档」零丢件）及纯文字易读排版。
- **与正式账本严格物理隔离**：`notes/` 绝不进入 `08`、`TIMELINE.md` 与 `lab export --mode formal`，`blind_reviewer` 角色调用一律返回 `403`。
- **三种按需启用方式**：
  1. 运行交互式配置向导 `lab --root ./my-study setup`，一步自选**语言版本（中文 / English）**、**目标客户端**以及**是否开启 Field Notes 扩展**；
  2. 启动或生成配置时按需附加 `--with-notes`（与主账本共用）或 `--mode notes-only`（脱离 `00~08` 独立使用）；
  3. Antigravity 用户可将核心插件 [plugins/antigravity/research-ledger](plugins/antigravity/research-ledger) 与独立可选扩展插件 [plugins/antigravity/research-ledger-field-notes](plugins/antigravity/research-ledger-field-notes) 按需分别安装。详见 [docs/FIELD_NOTES.md](docs/FIELD_NOTES.md)。

## 可选扩展二：研究复盘（Research Review · 只读）

**研究路线演进图与实验全景**。已批准方案及其明确派生的方案进入主线。独立草稿保留在「未关联」中，相关批次仍可在「实验全景与横向对比」查看。下图的两批实验均已结束，工件仍待校验，指标也尚未核准，不能直接引用。

![研究复盘的实验表格，两次运行都结束，工件待校验，指标未核准](docs/images/experiments-zh.png)

**研究时间线回放**。面板与 `TIMELINE.md` 共用里程碑范围，包含实验批次、失败记录、历史补录和决策。下图的最新台账序号是 6，最近里程碑是 5，因为第 6 条是普通指标登记。[查看复盘说明](docs/RESEARCH_REVIEW.md)

![第 5 个事件发生时的研究现场，左侧可选初始化和两次批次登记](docs/images/timeline-zh.png)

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

## 核心设计保障

| 核心能力 | 工程与验收保障 |
| --- | --- |
| **唯一权威定序** | 支持 `git_main_authority`（分支提交不可变 `.research-lab/events/*.json`；`lab rebuild` 严格按 `main` 首父合并历史经 `git log`/`git show` 重建，完全隔离未合入分支与工作区脏事件，后合入事件绝不改写既有 `ledger_seq`）与 `mcp_server_authority`（中心 SQLite 单事务原子定序 + 离线 `outbox` ACK 回执）。 |
| **远程强认证与服务端可核验审批** | 远程 Streamable HTTP 默认强制要求有效 Bearer Token（缺省或无效凭据一律返回 `401`，会话绑定已认证角色）。审批凭据由本地 gitignore 保护的服务端密钥（`.research-lab/approval_secret.key`）进行 HMAC-SHA256 签发并绑定 `content_sha256` 与 `grant_scope`；审批复用仅接受服务端已签发记录或可独立 HMAC 验签的凭据（伪造/篡改直接 `403` 拦截），同时保留零二次审批与 TOCTOU `PROPOSAL_STALE` 精确 Diff。 |
| **批次与结论分层级联** | `Batch` 只挂工程状态（运行/校验）；`Claim` 按 5 元组主键独立挂接 6 态引用状态（含 **`暂缓引用`**），更正仅沿 `derived_from` 精准级联派生指标，不连坐无关指标。 |
| **未达门槛中性处理** | 低于预登记门槛只记录中性事实 `低于预登记门槛（待复盘归因）`，严禁脚本自动定性“方法无效”误导写作 Agent。 |
| **按范围/可见性选料的原子导出** | 局部冲突绑定具体 `scope_key`，透明展示在 `08` 顶部，绝不阻塞范围外模块。`lab export` 不再整目录复制 `evidence/`，默认仅允许 `public` 可见性，按范围清单从内容寻址库打包并逐项复核 SHA-256、解析校验全部 `ev://` 链接，先在暂存目录完成全量校验，全部通过后再原子发布（校验失败不破坏已有导出目录）。 |
| **不可变证据版本与跨机 >20 MB 补传** | 每个 `ev://<id>` 永久固定到不可变 SHA-256 内容版本（同版本允许从 `local_only` 升级为 `hosted_available`，禁止覆写；内容变动用 `--new-version` 签发 `@v2`/`@vN` 并保留旧引用，支持 `ev://<id>@sha256:<prefix>` 摘要校验）。`lab reconcile --remote <url>` 经真实 HTTP 自动上传 ≤20 MB 证据并登记 >20 MB `local_only` 摘要；`lab evidence push --remote <url>` 经 `PUT /evidence/<id>/upload`（`Expect: 100-continue`）流式补传 >20 MB 原始件，配套流式脱敏、角色隔离、32 KB 分页限流与不可信数据边界标记。 |
| **全记录零额外模型调用** | 工件上报、哈希校验、门槛比对、任务收尾对账、视图渲染与审阅包导出 100% 由确定性脚本完成。 |

## 多客户端适配矩阵

| 客户端 | 传输协议 | 一键配置命令 | 审批交互方式 |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup` 或 `lab setup-client antigravity --out-dir ...`（核心：[research-ledger](plugins/antigravity/research-ledger)，可选扩展：[field-notes](plugins/antigravity/research-ledger-field-notes)） | MCP Apps 侧边面板（`text/html;profile=mcp-app`）+ 终端 TUI |
| **OpenAI Codex CLI** | `stdio` / Streamable HTTP | `lab setup-client codex`（`config.toml` + `AGENTS.md`） | 服务端 403 硬拦截 + 终端 `lab review` / Git PR |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae`（`.trae/mcp.json`） | 终端 `lab review` / Git PR |
| **WorkBuddy** | `stdio` / Streamable HTTP | `lab setup-client workbuddy`（自定义连接器） | 终端 `lab review` / Git PR |
| **CodeBuddy Code Web UI** | `stdio` / Streamable HTTP | `lab setup-client codebuddy --mode full --with-review` | MCP Apps / `lab review` |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness`（`cordis.patch.yml`） | 终端 `lab review` / Git PR |
| **Claude Code / Cursor / 通用 MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | 终端 `lab review` / Git PR |

详细配置步骤见 [多客户端接入指南](docs/CLIENT_SETUP.md)。

## 快速开始

> 第一次使用？推荐先看 [5 分钟上手教程](docs/TUTORIAL_ZH.md)，按真实一天流程串完主账本与可选现场笔记扩展。

```bash
# 安装（Python 3.11+，零外部运行时依赖）
pip install -e .

# 30 秒跑完内置双模板 Demo（科研包 + 个人开发包）
python examples/run_demo.py
```

**0.4.0 插件接入**。安装上面的 Python 包后，Codex 用户可按[本地插件说明](plugins/codex/README.md)构建并安装。Antigravity 用户可用 `lab setup-client antigravity --multi-project --mode full --with-review --lang zh --out-dir ~/.gemini/config/plugins/research-ledger` 生成全功能包。已有配置请先备份。

两个插件共用三个 Skill 和五份参考文档。用 `get_plan` 查询方案，`draft_plan` 新建或更新草稿。CLI 支持 `lab draft-plan`、`lab record-batch`、`lab record-claim` 和 `lab call`。[参数说明](src/research_ledger/data/templates/references/tools.md) · [示例](src/research_ledger/data/templates/references/examples.md)

> 以下初始化示例使用新空目录，避免覆盖同名的 README 和 AGENTS 文件。已有档案请跳过初始化，先用 `lab --root ./my-study status` 核对身份。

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

# 3. 交互式配置向导：一步自选语言版本（zh/en）、是否启用 Field Notes 可选扩展及目标客户端
lab --root ./my-study setup
# 或通过参数直接生成指定客户端配置（默认 --mode core 仅含核心账本）：
# lab --root ./my-study setup-client codex --transport stdio --lang zh --mode core
# lab --root ./my-study setup-client codex --transport stdio --lang zh --with-notes

# 4. 打开零端口终端交互审批面板（支持本地或 --remote 远程审批）
lab --root ./my-study review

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

## 运行全套自动化验收测试

```bash
pip install -e ".[dev]"
python -m pytest -v
```

## 开源许可（非商用免费 · 商用需授权）

本项目采用 **PolyForm Noncommercial License 1.0.0**（[LICENSE](LICENSE)）：
- 个人自用、学术科研、教学与非商业用途免费开放；
- **任何商业用途必须另行获得著作权人书面授权。**
