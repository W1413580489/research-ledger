# WorkBuddy 与 TraeWork 桌面预览包

## 安装与首次建档

使用本次构建的对应 preview.zip，旧版安装器可能要求先提供账本。核对 SHA256SUMS 后解压到固定的私人目录，使用带 venv 和 ensurepip 的 Python 3.11+。Windows 可将 python3 换成 py -3.12。请在解压目录执行。

~~~sh
python3 install.py install
python3 install.py check
~~~

默认多项目模式无需已有账本。安装器创建 .runtime 和 local-mcp.json，不会创建项目或更改宿主设置。检查会启动本地 stdio 服务并验证工具列表，多项目模式还会在隔离的登记目录验证未绑定状态。通过只说明本机服务可用。

**固定已有账本**时，改用以下安装命令。旧命令 install 后直接接档案路径也可用。切换模式后重新导入配置，重启连接器。

~~~sh
python3 install.py install --fixed-root "/absolute/path/to/ledger"
~~~

1. 把 local-mcp.json 内容导入 WorkBuddy 的自定义连接器或 TraeWork 的本地 MCP 手动配置。文件包含本机绝对路径，请勿公开。
2. 上传内层 research-ledger.zip，笔记和复盘技能可按需添加。不要上传整个桌面包。
3. 在测试工作区说「帮我给这个项目建立工程版账本」。有原生问答时按提示填写，否则直接回复项目名、模板、空目录及是否绑定工作区。支持 MCP Apps 的客户端还可打开插件面板。WorkBuddy 和 TraeWork 的实际弹窗与导入均待实机验证。
4. 工作区绑定后重新打开原项目，要求 AI 核对名称和 UUID。若目标已有账本，只接续已有档案。仅当前会话需要宿主提供可靠会话标识。

**没有弹窗或找不到 lab 时**，安装输出会列出配套 CLI 路径。下例在已存在的工作区创建一个新工程档案并写入工作区锚点，执行前请替换路径、确认目录未被占用。Windows PowerShell 将 .runtime/bin/lab 换成 .\.runtime\Scripts\lab.exe。

~~~sh
.runtime/bin/lab bind create --workspace "/path/to/code" --ledger "/path/to/code/项目审阅包" --name "示例" --profile personal-dev
~~~

若服务仍报告 no_session_or_window_context，且宿主无法提供匹配的工作区，可改用上面的固定模式指向已建档的子目录。不要重复建档。仅希望临时查看时不要改为持久绑定。

- [WorkBuddy 技能](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market) 进入技能 → 添加技能 → 上传技能。
- [TraeWork 技能](https://docs.trae.cn/work_skills) 使用技能上传入口。每个 ZIP 根目录提供含名称和描述的 SKILL.md。

更新时把新版解压到另一固定目录，安装检查通过后替换客户端配置及技能。保留旧目录和旧技能包以便回退。同目录重装将重写本地配置。卸载时先在客户端禁用并删除连接器和技能，关闭服务，执行 `python3 install.py uninstall`，再按需清理专用解压目录。安装器保留虚拟环境、配置和项目数据。

### 注册材料草案

| 字段 | 内容 |
|---|---|
| 展示名称 | Research Ledger 研究账本 |
| 用途 | 接续研究项目、登记实验与证据、保存现场笔记、只读复盘、提交人工待审事项 |
| 接口 | 本地 stdio，默认多项目，可固定单项目，full 并启用 review。技能仅提供操作指引，三个技能共享同一服务权限 |
| 数据与授权 | 服务以当前系统用户运行，按请求读取或写入账本和相关文件。宿主可能将工具输入和结果传给模型服务，先核对宿主数据政策。正式审批由人完成 |
| 凭据 | 本地包无需远端令牌。不要在技能包里保存密钥、真实研究数据或用户配置 |
| 分发 | PolyForm Noncommercial 1.0.0，附 LICENSE。上架前确认平台条款与分发授权 |
| 待发布主体提供 | 主体名称、支持联系方式、隐私政策地址、授权证明和平台要求的其他字段 |

### 开发者复验

在仓库根目录安装 setuptools>=68、wheel 和 pytest 后运行 `python plugins/desktop/build.py`。将环境变量 LEDGER_TEST_KITS 设为 1 后运行 `python -m pytest tests/test_desktop_release.py`。仅测试自己刚构建的包。产物位于 dist/desktop。

## P0 · macOS 源码安装与实机验收

已有 macos-latest 的 Python 3.11 / 3.12 CI 配置，待记录运行链接。优先 Apple Silicon，Intel 单列验证。从源码根目录使用 Python 3.11+ 执行，将 PROJECT 改为已初始化的测试账本。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
PROJECT="$HOME/研究 项目"
.venv/bin/lab --root "$PROJECT" setup-client workbuddy --transport stdio
.venv/bin/lab --root "$PROJECT" setup-client traework --transport stdio
echo "$PWD/.venv/bin/research-ledger-mcp"
```

将 JSON 的 command 改为最后输出的完整路径，保留 args 数组。从 Finder 冷启动，检查中文和空格路径、双项目切换、重启绑定、笔记保存重开、复盘页面与人工审批。记录系统、芯片、客户端版本及失败步骤。

## P0 · 本地注册，均待实机

- [WorkBuddy](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Connector) 在连接器管理 → 自定义连接器使用 workbuddy 配置。
- [TraeWork](https://docs.trae.cn/work_remote-mcp-server) 在设置 → MCP → 本地 → 创建 → 手动配置使用 traework 配置。TRAE IDE 单独配置。

仅粘贴相应 JSON。使用脱敏测试账本验证工具列表、项目身份、只读查询、提案写入、代理审批被拒、禁用和移除。HTTP 单独测试，在私人设置中填写代理令牌。

## P1 · 原生插件和市场上架

- [ ] 分别核实 WorkBuddy 和 [TraeWork 插件市场](https://docs.trae.cn/work_plugins) 的开发者入口、地区、主体、清单规范及审核条款。公开投稿资格待确认。不得套用其他产品清单或改写客户端私有数据库。
- [ ] 准备权限、数据流、隐私说明、许可证审查、卸载和回退方案。通过官方渠道和获授权账号提交，保存回执与公开链接。
- [ ] 其他客户端按相同流程逐项登记配置生成、本地注册、实机验收、提交审核和正式上架状态。
