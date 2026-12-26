# WorkBuddy 与 TraeWork 客户端适配

桌面客户端支持通过自上传适配包快速接入（不改写客户端私有数据库）。源码接入方式见[多客户端接入指南](CLIENT_SETUP.md#desktop-client-compatibility)。

## 一键生成用户自上传适配包（推荐）

一行命令输出完整目录（含原生插件目录与压缩包、可直接导入的 `mcp-config.json`、以及 3 个独立可上传 Skill ZIP）：

```bash
# TraeWork（含 .trae-plugin/plugin.json、.mcp.json、skills-zip/ 与 mcp-config.json）
lab bundle traework --out ./traework-bundle --lang zh --uv

# WorkBuddy / CodeBuddy（含 marketplace.json、.codebuddy-plugin/plugin.json、rules/、skills-zip/ 与 mcp-config.json）
lab bundle workbuddy --out ./workbuddy-bundle --lang zh --uv
```

未安装 `uv` 时省略 `--uv`，将自动绑定当前 Python 环境。如需锁定单个已有档案，追加 `--root /path/to/ledger --fixed-root`。

## 开发者参考

### 注册材料草案

| 字段 | 内容 |
|---|---|
| 展示名称 | Research Ledger 研究账本 |
| 用途 | 接续研究项目、登记实验与证据、保存现场笔记、只读复盘、提交人工待审事项 |
| 接口 | 本地 stdio，默认多项目，可固定单项目，full 并启用 review。技能仅提供操作指引，三个技能共享同一服务权限 |
| 数据与授权 | 服务以当前系统用户运行，按请求读取或写入账本和相关文件。宿主可能将工具输入和结果传给模型服务，先核对宿主数据政策。正式审批由人完成 |
| 凭据 | 本地包无需远端令牌。不要在技能包里保存密钥、真实研究数据或用户配置 |
| 分发 | MIT，附 LICENSE。上架前确认平台条款与分发授权 |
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
