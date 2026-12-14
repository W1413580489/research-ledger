# Codex 本地插件测试

本地市场使用 [OpenAI 支持的 Codex 兼容布局](https://developers.openai.com/plugins/build/plugins)，通过显式路径启动已安装的 `research-ledger-mcp`。无需注入脚本、钩子、远程注册或上传项目。

**默认启用多项目显式绑定、「研究档案身份证」与跨对话工作区顺延机制（`--multi-project`）**：安装时不再把插件死绑到某一个账本文件夹，避免在不同会话/项目之间发生跨项目混写，同时与 Antigravity 插件保持完全一致的交互与安全防线。

- **首次安装必先填写「研究档案身份证」**：本机尚无已登记研究档案时，首次打开任一面板会自动展开「研究档案身份证 · 首次使用设置」；未填前磁盘零生成、全部读写被拦截（`LEDGER_UNBOUND`）。只需点击「选择文件夹…」弹出系统文件资源管理器选定目录（兼容粘贴带引号路径）、填写项目名称并选择 **科研实验模式（00～08）** 或 **工程开发模式（00～06）**，点击「生成研究档案并生效」即可签发不可变 `project_uuid`（`rlid-...`）并激活（研究目标与计划摘要延后补充；非空目录硬拦截防覆盖）。
- **三种隔离与应用范围**：
  - **仅本次窗口（默认）**：仅保存在当前面板内存中，A/B 窗口完全隔离；
  - **仅当前会话**：当客户端通过官方协议字段（如 `_meta["openai/session"]`）提供可靠会话标识时自动解锁；
  - **绑定工作区（换新对话自动顺延）**：在工作区根目录写入极简 `.research-ledger.json`（仅含 `project_uuid` 与项目名，零绝对路径）；若留空独立工作区框，会自动复用上方目录作工作区并在其下建 `研究审阅包` 子目录隔离代码与审阅包。上下文满了新开对话后，Codex Agent 依据内置 `skills/` 规程调用 `binding_resume(workspace_path)` 自动接续同一项目，绝不静默切换或跨项目串写。
- **官方 Skills 协同说明书（零钩子、零脚本注入）**：随插件标准打包 `skills/research-ledger`、`skills/field-notes`、`skills/research-review`（遵循 OpenAI Codex `.codex-plugin/plugin.json` 官方 `skills` 字段），明确只接续已批准锚点、按用户意图礼貌建议侧边打开面板，不越权、不刷屏。
- 禁止 Agent 自行推断或替用户绑定账本（服务端强制校验面板随机令牌或 `human_approver` 角色，且 `binding_select`/`binding_create_ledger`/`binding_pick_folder` 等均声明 `visibility: ["app"]`）。
- 绑定映射仅保存在用户本机私有目录的 `bindings.json` 中，不污染研究账本 `00~08` 目录。
- 若本机此前已安装过旧版 Codex 本地插件，需用最新版 `build_local.py` 重新构建并重装；若需模拟全新安装，先清理或隔离本机 `bindings.json`（可用 `--bindings-dir` 指定临时目录测试）。

在项目源码根目录、已安装本包的环境中执行。输出目录须为专用新目录，生成的配置含本机程序路径，请勿提交或分享。

```sh
# 推荐：构建多项目隔离版 Codex 本地插件（可选传 --root 预登记一个账本到选择器列表，不锁定）
python plugins/codex/build_local.py --output /path/to/local-market --lang zh
# 或同时把已有账本预登记到本机选择器：
python plugins/codex/build_local.py --root /path/to/ledger --output /path/to/local-market --lang zh

# 如确需单项目锁定安装，可显式追加 --fixed-root：
python plugins/codex/build_local.py --root /path/to/ledger --fixed-root --output /path/to/local-market

codex plugin marketplace add /path/to/local-market
codex plugin add research-ledger@ledger-local
codex plugin list --marketplace ledger-local --json
```

也可用 `lab bind add /path/to/another-ledger` 将更多已有研究账本登记到选择器，或直接在首次打开面板时点击「＋ 打开其他账本文件夹」/「＋ 新建研究账本」。

- 相同账本的旧直连配置应在确认插件成功加载后停用，避免同一工具出现两次。请保留其他 MCP 配置。
- 重开客户端，在插件列表确认「研究账本」已启用。首次打开科研现场笔记、研究复盘或候选决策审阅台时，确认弹出账本选择器并默认选中「仅本次窗口」；绑定后顶部显示 `📁 <项目名> ▾`，可随时查看路径、切换账本或解除绑定。
- 代理面板只读审批。请在账本所在电脑运行 `lab --root /path/to/ledger review --gui`（或终端 `lab --root /path/to/ledger review`）完成人工确认，再回到卡片刷新。
- 撤销测试时，先用 `codex plugin remove research-ledger@ledger-local` 卸载，再用 `codex plugin marketplace remove ledger-local` 取消本地市场，按需恢复旧连接。不会删除账本。

## 0.4.0 工作流与本地 CLI

使用同一虚拟环境安装当前仓库、运行构建脚本和解析 research-ledger-mcp。先用 python -m pip install . 安装，再将该环境的 Scripts（Windows）或 bin（其他系统）加入 PATH。若 PATH 中还有旧版 lab，直接指定新环境下的 lab 可执行文件。

- MCP 新增 get_plan 和 draft_plan。创建派生草稿时明确给出已有父方案的 derived_from。草稿写入会刷新账本视图，不会审批方案。
- CLI 提供 draft-plan、record-batch、record-claim 子命令。用 --schema 查参数，--input 读取 UTF-8 JSON 文件。lab call --help 列出本地 Agent 可用的其他操作。
- 首次接手先看核心 SKILL.md。三个技能及五份参考资料由 research_ledger/data/templates 统一构建，打包时不要只拷贝入口文件。
- 进程启动后才会注册新工具。升级后在新会话核对技能与工具清单，原来打开的面板可能仍使用旧进程。
