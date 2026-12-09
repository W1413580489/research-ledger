<div align="center">

# Research Ledger

**多 Agent 研究资料包与项目台账治理引擎**

SQLite 单事务权威 · 角色隔离 MCP · 防篡改内容哈希审批 · 确定性只读视图

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-10B981)](#快速开始)
[![MCP 2025-03-26](https://img.shields.io/badge/MCP-stdio%20%26%20Streamable%20HTTP-6366F1)](docs/CLIENT_SETUP.md)
[![License: PolyForm Noncommercial 1.0.0](https://img.shields.io/badge/License-PolyForm%20Noncommercial%201.0.0-F59E0B)](LICENSE)

[English README](README.md) · [多客户端接入指南](docs/CLIENT_SETUP.md) · [中英双语术语词典](docs/GLOSSARY.md) · [存量项目迁移指南](docs/MIGRATION.md)

</div>

---

**Research Ledger** 解决多 Agent 会话与跨客户端协作（**Antigravity**、**Codex CLI**、**TRAE**、**WorkBuddy**、**DeepSeek Harness**、**Claude Code**、**Cursor**）中的上下文漂移、历史记录被覆写、口头结论失真与跨机断链问题。

系统采用**通用治理内核 + 可插拔领域模板包（Profile）**架构，零外部运行时依赖：
- **`academic-research`（科研与论文实验包）**：完整 `00~08` 科研文档骨架，含题池冻结卡点、预登记门槛、结论血缘级联与盲核隔离。
- **`personal-dev`（个人项目开发包）**：轻量 `00~06` 软件开发骨架（项目愿景、架构选型、架构决策 ADR、待做/已完成迭代、避坑录、当前进度）。

## 系统架构总览

![Research Ledger 架构总览](docs/images/architecture-overview-zh.jpg)

## 候选决策审阅与自动进度页示例

![候选决策审阅台与 08 当前进度页示例](docs/images/workflow-preview-zh.jpg)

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

初始化自己的项目：

```bash
# 1. 初始化项目（个人开发项目改用 --profile personal-dev）
lab --root ./my-study init \
  --name "示例评测研究" \
  --objective "在固定预算下评估证据绑定校验机制" \
  --plan "冻结基线 → 主批运行 → 裁决与导出" \
  --profile academic-research \
  --authority git_main_authority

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
