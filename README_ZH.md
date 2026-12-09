<div align="center">

# Research Ledger

**多 Agent 科研实验记录与项目协同记忆库（Skill + MCP）**

让不同 AI 助手与客户端共享同一份可核验的实验账本与最新进度，彻底告别手动复制转发。

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[English README](README.md) · [多客户端接入指南](docs/CLIENT_SETUP.md) · [中英双语术语词典](docs/GLOSSARY.md) · [存量项目迁移指南](docs/MIGRATION.md)

</div>

---

## 这是什么工具？（内置 Skill + MCP 双形态）

本仓库同时提供**本地 `Skill`** 与 **跨客户端 `MCP` 服务**两种即插即用的协同方式，底层共用一套零外部依赖的 Python 核心引擎：
- **本地 `Skill` + Git 工作区模式（`SKILL.md` + `AGENTS.md` + `lab` CLI + Git 防呆钩子）**：适合已经在同一本地工作区或 Git 仓库内进行多 Agent 协同的用户；
- **跨客户端 `MCP` 服务模式（`research-ledger-mcp`，支持 `stdio` 与 Streamable HTTP）**：适合在 **Antigravity、Codex CLI、TRAE、WorkBuddy、DeepSeek Harness、Claude Code、Cursor** 等不同客户端之间、甚至跨多台电脑协作且没有共享目录的场景。

### 它具体解决什么问题？

在科研实验或复杂项目开发过程中，你往往需要在多个会话、多个 Agent 甚至不同客户端之间来回切换——一个跑实验、一个做独立复核、一个写论文初稿、一个写下一轮代码。如果缺少统一的记录与权限机制，你很快就会沦为“人肉传话筒”，反复手动转发聊天上下文，同时面临**历史实验被误覆写、不同会话数字口径打架、踩过的坑反复重踩、本机路径换端断链**等问题。

**Research Ledger 把多 Agent 协作沉淀为一套可追溯、自动同步、防越权的共享记忆层：**
- **支撑论文初稿写作**：每条可引用数字精确绑定到「题池、对照组、指标、证据版本、批次」，严格区分 `可引用（正式口径）`、`受限可引用（必带解释边界）`、`暂缓引用` 与 `未核准`，让写论文的 Agent 不再乱编或误引过期数字；
- **全链路研究复盘与防踩坑**：自动维护演进时间线，结构化沉淀技术故障、未达预登记门槛的待查项、事后效度降级与被放弃的死胡同路线，避免新接手的 Agent 重复走老路；
- **辅助下一轮实验设计与零复述交接**：任何新会话打开唯一现行入口 `08-当前研究进度.md`，就能一眼看清当前主线、冻结基线、待裁决冲突与下一步计划，无需人工重述历史；
- **同样适用于个人项目开发**：一键切换 `--profile personal-dev`，即可用同一套引擎沉淀项目愿景、架构决策（ADR）、迭代测试验证与避坑录。

## 系统架构总览

![Research Ledger 架构总览](docs/images/architecture-overview-zh.jpg)

## 候选决策审阅与自动进度页示例

![候选决策审阅台与 08 当前进度页示例](docs/images/workflow-preview-zh.jpg)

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
| **唯一权威定序** | 支持 `git_main_authority`（分支提交不可变 `.research-lab/events/*.json`，本地 `.sqlite` 自动忽略并从 `main` 确定性重建）与 `mcp_server_authority`（中心 SQLite 单事务原子定序 + 离线 `outbox` ACK 回执）。 |
| **零二次审批与防篡改** | 文档写入规则（`自动生成只读` / `自由编辑` / `只追加留痕`）与 4 类人工审批事件彻底解耦。审批凭据绑定 `content_sha256` 与 `grant_scope`，提交前若被修改则返回 `PROPOSAL_STALE` 与精确 Diff；已批准同步与历史补录无需二次审批。 |
| **批次与结论分层级联** | `Batch` 只挂工程状态（运行/校验）；`Claim` 按 5 元组主键独立挂接 6 态引用状态（含 **`暂缓引用`**），更正仅沿 `derived_from` 精准级联派生指标，不连坐无关指标。 |
| **未达门槛中性处理** | 低于预登记门槛只记录中性事实 `低于预登记门槛（待复盘归因）`，严禁脚本自动定性“方法无效”误导写作 Agent。 |
| **作用域冲突隔离** | 局部冲突绑定具体 `scope_key`，透明展示在 `08` 顶部，绝不阻塞其他模块更新与范围外正式审阅包导出。 |
| **跨端证据五道硬防线** | ≤20MB 核心证据自动托管内容寻址存储（`已托管可用`）；>20MB 大文件留源机传摘要按需 `lab evidence push`。强制逻辑 `ev://` 索引防路径穿越、入库脱敏、角色可见性隔离（防破盲/泄题）、32KB 分页限流与不可信数据边界标记。 |
| **全记录零额外模型调用** | 工件上报、哈希校验、门槛比对、任务收尾对账、视图渲染与审阅包导出 100% 由确定性脚本完成。 |

## 多客户端适配矩阵

| 客户端 | 传输协议 | 一键配置命令 | 审批交互方式 |
| --- | --- | --- | --- |
| **Antigravity** | `stdio` / Streamable HTTP | `lab setup-client antigravity --out-dir ...`（内置 [插件包](plugins/antigravity/research-ledger)） | MCP Apps 侧边面板（`text/html;profile=mcp-app`）+ 终端 TUI |
| **OpenAI Codex CLI** | `stdio` / Streamable HTTP | `lab setup-client codex`（`config.toml` + `AGENTS.md`） | 服务端 403 硬拦截 + 终端 `lab review` / Git PR |
| **TRAE IDE** | `stdio` / Streamable HTTP | `lab setup-client trae`（`.trae/mcp.json`） | 终端 `lab review` / Git PR |
| **WorkBuddy** | `stdio` / Streamable HTTP | `lab setup-client workbuddy`（`.workbuddy/mcp.json`） | 终端 `lab review` / Git PR |
| **DeepSeek Harness (`dsh`)** | `stdio` / Streamable HTTP | `lab setup-client deepseek-harness`（`cordis.patch.yml`） | 终端 `lab review` / Git PR |
| **Claude Code / Cursor / 通用 MCP** | `stdio` / Streamable HTTP | `lab setup-client claude-code` / `cursor` / `generic` | 终端 `lab review` / Git PR |

详细配置步骤见 [多客户端接入指南](docs/CLIENT_SETUP.md)。

## 快速开始

```bash
# 安装（Python 3.11+，零外部运行时依赖）
pip install -e .

# 30 秒跑完内置双模板 Demo（科研包 + 个人开发包）
python examples/run_demo.py
```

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

# 2. 一键生成隔离的 4 角色凭据（自动写入 .gitignore）
lab --root ./my-study auth init

# 3. 一键生成对应客户端标准配置
lab --root ./my-study setup-client codex --transport stdio

# 4. 打开零端口终端交互审批面板（支持本地或 --remote 远程审批）
lab --root ./my-study review

# 5. 任务结束零模型对账 & 导出阶段审阅包
lab --root ./my-study reconcile
lab --root ./my-study export --out ./review-pack --mode formal

# 6. 启动 MCP 服务端（stdio 或 Streamable HTTP 2025-03-26）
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
