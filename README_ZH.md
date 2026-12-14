# Research Ledger

**换一个 Agent，接着做同一项研究。** 让接手的人和 AI 都能查清楚，哪些实验跑过、原始证据在哪里、哪些结论可以写进论文。

[English](README.md) · [快速开始](#快速开始) · [接入指南](docs/CLIENT_SETUP.md) · [状态与术语词典](docs/GLOSSARY.md) · [存量项目迁移](docs/MIGRATION.md)

![从方案到人工裁决的五个环节](docs/images/lifecycle-flow-zh.svg)

**0.4.0** · Python 3.11+ · 运行时仅依赖标准库 · [PolyForm Noncommercial 1.0.0](LICENSE)

## 一次实验结束后，下一位助手能看到什么？

假设你让一个 Agent 对照 12 条标签检查两组预测。它分别记录了 6 次和 8 次匹配。第二天换到另一个客户端，你问“能把这组结果写进论文吗？”

![研究复盘的实验表格，两次运行都结束，工件待校验，指标未核准](docs/images/experiments-zh.png)

**现在还不能。** 上图中两批都已运行结束，但工件仍待校验，指标也未核准。接手的 Agent 可以找回原始输出、复核记录和说明限制。只有标记为 `citable` 的结论可以直接引用，`citable_restricted` 还必须附上适用边界。

> 本页截图来自 0.4.0 的 MCP 面板，使用合成数据演示。截图中的数量只用于说明操作流程。

## 快速开始

在仓库根目录运行。建议先激活独立的 Python 环境，确保 `python`、`lab` 和 `research-ledger-mcp` 来自同一环境。

```bash
python -m pip install .
python examples/run_demo.py
```

演示会在临时目录体验科研和工程两种模板。接下来任选一种接入方式。

### Codex 本地插件

```bash
python plugins/codex/build_local.py --output ../ledger-market --lang zh
codex plugin marketplace add ../ledger-market
codex plugin add research-ledger@ledger-local
codex plugin list --marketplace ledger-local --json
```

新开会话检查插件。生成的本地市场含本机可执行文件路径，请留在本机。如果已配置同一服务的直连 MCP，请避免重复加载。[安装、验证与卸载](plugins/codex/README.md)

### Antigravity 全功能插件

```bash
lab setup-client antigravity --multi-project --mode full --with-review --lang zh --out-dir ~/.gemini/config/plugins/research-ledger
```

首次安装使用新目录。升级前备份已有配置。全功能包和 Codex 共用三个技能和三个面板。需要按需安装时，可分别选择[核心](plugins/antigravity/research-ledger)、[笔记](plugins/antigravity/research-ledger-field-notes)和[复盘](plugins/antigravity/research-ledger-review)。

### 本地命令行

使用新的空目录。已有档案请跳过初始化，先用 `status` 核对项目名和 UUID。直接在已有代码目录初始化可能覆盖同名的 README 和 AGENTS 文件。

```bash
lab --root ./my-study init --name "分类小试" --objective "核对预测与标签" --plan "比较两组预测" --lang zh
lab --root ./my-study status
lab --root ./my-study draft-plan --schema
lab --root ./my-study call review_experiments
```

[五分钟教程](docs/TUTORIAL_ZH.md) · [实验清单与 JSON 示例](src/research_ledger/data/templates/references/examples.md) · [命令参数](src/research_ledger/data/templates/references/tools.md)

## 先选档案，再决定谁能接续

多项目模式下，首次打开面板会出现「研究档案身份证」。选择已有档案，或指定空目录、项目名和模板。科研模板以 **08 当前研究进度** 为入口，工程模板以 **06 当前项目进度** 为入口。目标和计划可以后补。

| 使用范围 | 适用场景 | 生效条件 |
| --- | --- | --- |
| 仅本次窗口 | 两个面板分别查看不同项目 | 只在该面板保留 |
| 仅当前会话 | 同一段对话连续记账 | 宿主提供可靠的会话标识 |
| 绑定工作区 | 新开对话继续同一项目 | 用户确认绑定后，Agent 通过 `binding_resume` 核对锚点或本机绑定 |

绑定工作区时，留空独立工作区路径可将所选目录作为工作区，档案放入其下的 `研究审阅包/`。工作区的 `.research-ledger.json` 标识项目。跨设备使用还需在目标机器登记相同档案或连接同一服务。

![Codex、Antigravity 和 CLI 访问同一档案及其进度、复盘与提案](docs/images/architecture-overview-zh.svg)

## 三个面板，各自解决一个问题

### 研究复盘 · 当时知道什么？

路线图只把已批准方案及明确派生的方案接入主线。独立草稿收在「未关联」，批次仍能在实验全景里找到。切换至时间线，可以回看当时的证据与后来变化。

![第 5 个事件发生时的研究现场，左侧可选初始化和两次批次登记](docs/images/timeline-zh.png)

图中最新台账序号是 6，最近里程碑是 5。第 6 条记录是指标登记。时间线与 `TIMELINE.md` 共用里程碑范围，普通指标和草稿修改不会逐条生成节点。[复盘与可比性](docs/RESEARCH_REVIEW.md)

### 科研现场笔记 · 哪些想法还需要验证？

明确要求保存时，Agent 逐字记录选中的片段。未选分桶时进入「未分类」。笔记可以单独整理，复盘面板不会读取笔记正文。[笔记指南](docs/FIELD_NOTES.md)

![现场笔记中的未分类、支持证据、反例与风险等分桶](docs/images/field-notes-preview-zh.png)

### 候选决策审阅台 · 哪些变化需要人拍板？

更换研究目标、冻结数据或协议、定稿方案和裁决引用资格，均有独立的审批流程。Agent 可提交提案并核对待审状态。人工审阅可使用 `lab --root ./my-study review --gui` 或终端 `lab --root ./my-study review`。

![待审的探索方案，Agent 会话只读](docs/images/workflow-preview-zh.png)

## 交给 Agent 的任务示例

> 接续当前工作区的档案，先核对项目身份。读取当前进度和时间线，列出仍缺少证据的批次和不能引用的结论。只读检查。

> 在已授权的小试范围内比较两组预测。保留输入版本、脚本和逐行输出，分别登记批次与指标。把方案交给我审阅，不要代批。

| 技能 | 它负责什么 | 进一步阅读 |
| --- | --- | --- |
| [research-ledger](src/research_ledger/data/templates/SKILL.md) | 接续档案、读写草稿、登记批次和结论、对账、交接 | [流程](src/research_ledger/data/templates/references/workflow.md) · [对象关系](src/research_ledger/data/templates/references/relationships.md) |
| [field-notes](src/research_ledger/data/templates/field-notes.md) | 保存用户原话、检索与分桶 | [现场笔记](docs/FIELD_NOTES.md) |
| [research-review](src/research_ledger/data/templates/research-review.md) | 只读复盘、批次比较、来源追踪 | [异常处理](src/research_ledger/data/templates/references/troubleshooting.md) |

## 证据和交接

- **运行清单**　把每批的 `run_manifest.json` 和产物放在 `evidence/runs/<batch_id>/`。核对扫描范围后执行 `lab --root ./my-study reconcile`。把输出指标放在 `summary.results` 中，避免误当成配置差异。
- **证据版本**　用 `ev://` 引用已登记的文件，用 SHA-256 核对内容。默认超过 20 MiB 的文件只登记摘要和校验值。标记为 `local_only` 时，其他设备可能无法读取原件。
- **项目交接**　执行 `lab --root ./my-study render` 刷新生成视图。检查待审项和引用限制后，按需用 `lab --root ./my-study export --out ./review-pack --mode formal --visibility public` 导出。
- **跨客户端**　支持本地 Git 主干或中心 MCP 服务作为权威来源。远程授权、角色隔离、TRAE、WorkBuddy、DeepSeek Harness、Claude Code 和 Cursor 配置见[多客户端接入指南](docs/CLIENT_SETUP.md)。

<details>
<summary>科研模板文件索引与写入规则</summary>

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
| `evidence/` | 运行清单与产物，按批次登记 | 证据内容变更时登记新版本 |

</details>

## 开发与测试

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
lab glossary
```

[词典源文件](src/research_ledger/data/vocab.json)区分可写状态和用于展示的术语。请同步维护[自动生成的中英词典](docs/GLOSSARY.md)。使用条款见 [LICENSE](LICENSE)。
