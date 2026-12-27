# Multi-Client Setup Guide / 多客户端接入指南

The timeline navigation option is shared by MCP Apps and the local review service. Plain-text clients can request the [grouped index](RESEARCH_REVIEW.md#grouped-timeline-index). If the server lacks navigation metadata, use the original timeline. Check the record_batch schema separately for summary.timeline_group before tagging new runs. Older clients may omit it. No connector configuration change is needed. [History preview](RESEARCH_REVIEW.md#history-preview) is read only on MCP Apps and loopback. Only the local interactive CLI can confirm links or undo. For [handoff](RESEARCH_REVIEW.md#task-handoff), check review_timeline for the handoff flag in the review-enabled service. No tokenizer is needed by clients or servers. Before recording, [look up and reuse groups](GROUPS.md) by plan. The server assigns new IDs.

## Updating an existing installation / 已安装用户升级

Local skill folders and generated plugins are copies. This project does not push updates to them. Upgrade the service where it runs, refresh the relevant skill and references in the client, restart the service and check a new conversation. For editable installs, inspect the actual source revision as well as package metadata. Avoid running a development checkout as a production server.

| 安装方式 | 更新与核对 |
| --- | --- |
| 手动复制或上传 Skill | 备份本地定制，更新 SKILL.md 及 references；核对客户端实际加载的副本 |
| Codex / Antigravity 本地插件 | 用目标版本在独立目录重新生成，比较配置、路径与自定义规则后再切换，重启 MCP |
| 本地 wheel / 可编辑源码 | 在对应 Python 环境升级 wheel 或切换到目标源码版本；可编辑安装的版本元数据可能滞后 |
| 远程 MCP | 服务维护者更新服务器，使用者单独核对本地 Skill 与工具列表 |

升级前后核对同一项目 UUID。无需重新 init、删除数据库或改写历史。复盘启用时，检查 review_timeline 的 schema 是否声明 grouped，旧服务使用默认回放。详见 [grouped timeline index](RESEARCH_REVIEW.md#grouped-timeline-index)。


Research Ledger exposes standard **MCP JSON-RPC 2.0** over both `stdio` and **Streamable HTTP (`2025-03-26`, `/mcp`, `Mcp-Session-Id`)**, plus `AGENTS.md`, `SKILL.md`, and the `lab` CLI.

> **Security Reminder / 安全提示**:
> 1. Run `lab --root <project> auth init` to generate isolated `agent`, `blind_reviewer`, `evaluator`, and `human_approver` tokens in `.research-lab/auth_tokens.json` plus the HMAC approval signing secret in `.research-lab/approval_secret.key` (both gitignored).
> 2. Remote Streamable HTTP (`research-ledger-mcp --transport http`) enforces mandatory Bearer authentication by default (`401 Unauthorized` when missing/invalid) and binds each `Mcp-Session-Id` to the authenticated role. Give AI clients **only** the `agent` (or `blind_reviewer`) token — **never** pass `human_approver` to an autonomous agent.
> 3. For cross-machine HTTP deployments over untrusted networks, always place a TLS reverse proxy (Caddy/Nginx) or private VPN (Tailscale/WireGuard) in front of `research-ledger-mcp --transport http`.

---

## 0. Interactive Setup Wizard (Choose Language & Optional Extensions) / 交互式配置向导

Run `lab setup` once after installing to pick your **language (`zh` / `en`)**, **modules** (`core` main ledger only [default], `full` ledger + optional Field Notes, or `notes-only` standalone), **AI client**, and **transport** (`stdio` / `http`):

```bash
lab --root /path/to/project setup
```

You can also pass flags non-interactively via `setup` or `setup-client`:

```bash
# Default core ledger only (English UI)
lab --root /path/to/project setup-client codex --lang en --mode core

# Opt-in: Core ledger + optional Field Notes extension (Chinese UI)
lab --root /path/to/project setup-client codex --lang zh --with-notes

# Standalone optional Field Notes extension only (no 00~08 ledger needed)
lab --root /path/to/notes setup-client codex --lang en --mode notes-only
```

---

## 1. Antigravity (Official Plugin Bundles — Core + Optional Field Notes & Research Review)

Antigravity automatically discovers native plugins placed under `~/.gemini/config/plugins/<name>/` (never hand-edit `~/.gemini/config/config.json` and never install unauthorized lifecycle hooks). Each bundle uses only official `plugin.json` top-level fields and standard MCP Apps (`text/html;profile=mcp-app`, `com.google.antigravity/ui` `aux_pane` / `global` entrypoints, `visibility: ["app"]` for UI-only binding tools).

- **Recommended (Multi-Project All-in-One with Research Archive Identity Card)**:
  ```bash
  lab setup-client antigravity --multi-project --lang zh --mode full --with-review \
    --out-dir ~/.gemini/config/plugins/research-ledger
  ```
- **Or Install Modular Plugins Separately** (`--multi-project` by default in `plugins/antigravity/*`):
  - Core (`plugins/antigravity/research-ledger/`):
    ```bash
    lab setup-client antigravity --multi-project --lang zh --mode core \
      --out-dir ~/.gemini/config/plugins/research-ledger
    ```
  - Optional Field Notes (`plugins/antigravity/research-ledger-field-notes/`):
    ```bash
    lab setup-client antigravity --multi-project --lang zh --mode notes-only \
      --out-dir ~/.gemini/config/plugins/research-ledger-field-notes
    ```
  - Optional Read-Only Research Review (`plugins/antigravity/research-ledger-review/`):
    ```bash
    lab setup-client antigravity --multi-project --lang zh --mode review-only \
      --out-dir ~/.gemini/config/plugins/research-ledger-review
    ```
- Open **Proposal Review (`候选决策审阅台`)**, **Field Notes (`科研现场笔记`)**, or **Research Review (`研究复盘`)** from the side pane `+` menu or left sidebar. On fresh install, the **Research Archive Identity Card (`研究档案身份证`)** opens automatically so you choose the folder and archive name before generating `00~08`.

---

## 2. OpenAI Codex CLI (`~/.codex/config.toml` or `.codex/config.toml`)

For the [Codex local plugin](../plugins/codex/README.md), build from the same Python environment as the installed package. Core includes the main skill and five references. To include all three skills use --mode full with the local builder. Use the full Antigravity bundle with `--multi-project --mode full --with-review` for the same tools. Avoid registering the same server twice.

For a direct MCP connection, Codex natively reads `AGENTS.md` at the repository root. Generate the TOML snippet:

```bash
lab --root /path/to/project setup-client codex --transport stdio
# Or remote Streamable HTTP:
lab --root /path/to/project setup-client codex --transport http --url https://your-host/mcp
```

Example (`~/.codex/config.toml`):
```toml
[mcp_servers.research-ledger]
command = "research-ledger-mcp"
args = ["--root", "/path/to/project", "--transport", "stdio"]
disabled_tools = ["approve_proposal", "defer_proposal", "dismiss_proposal"]
```

For human approvals in CLI workflows, run `lab --root /path/to/project review` (or `lab review --remote <url>`).

---

## 3. TRAE IDE

```bash
lab --root /path/to/project setup-client trae --transport stdio
```

Paste the generated JSON into TRAE Settings > MCP or `<project>/.trae/mcp.json` (enable **Project MCP** in TRAE Settings > MCP).

---

### Desktop client compatibility

Use the source installation and client-specific MCP configuration below. Client import and native question controls still require testing on each host.

| Client | Documented host capability | Interaction guidance |
| --- | --- | --- |
| WorkBuddy | [Custom connectors](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Connector). [CodeBuddy release notes](https://www.codebuddy.cn/docs/cli/release-notes/v2.168.0) describe AskUserQuestion for certain WorkBuddy subagents. | Try the skill in a new test workspace. If no question controls appear, reply in text. The exact three-question card and MCP Apps panel are unverified. |
| TraeWork | [Local MCP configuration](https://docs.trae.cn/work_remote-mcp-server) and [skills](https://docs.trae.cn/work_skills). | Start with text. Native question availability and the MCP Apps panel remain unverified. |

**Test boundary.** Automated tests cover local stdio with simulated session identifiers. The README screenshots use the actual plugin UI in Edge with a simulated host. Neither check establishes client import, automatic question rendering or real session continuity.

**Host acceptance checklist.** Record client version, mode and OS. Import the matching connector and skill, request a new archive, cancel once and verify no project was created. Then confirm a test workspace, restart the chat and compare UUIDs. Check session isolation with a second archive if a session ID is available. Record native questions, plain text and embedded panel support separately. If the host provides no usable binding context, choose a fixed archive explicitly.

### TraeWork Desktop

For source installs run `lab setup-client traework --multi-project --mode full --with-review`. To pin an existing archive use `lab --root /absolute/project setup-client traework`. Paste the JSON in Settings → MCP → Local → Create → Manual configuration. See [desktop validation](DESKTOP_ZH.md).

## 4. WorkBuddy Desktop and CodeBuddy Code Web UI

For manual WorkBuddy use, open a local browser window as described in section 8. For optional agent tools, import the template through [Custom connector](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Connector). The desktop app's config file location is not assumed.

For [CodeBuddy Code](https://www.codebuddy.cn/docs/cli/mcp), install the generated server entry in `~/.codebuddy/.mcp.json` or project `.mcp.json`. Enable the server in the Web UI and invoke `note_open` or `review_open`. Keep interactive tool permissions enabled. An authorization refusal must leave the draft intact.

```bash
lab setup-client workbuddy --multi-project --mode full --with-review --transport stdio
lab --root /path/to/project setup-client codebuddy --mode full --with-review
```

---

## 5. DeepSeek Harness (`dsh` / Cordis)

1. Install the official MCP client plugin in your `dsh` profile:
   ```bash
   dsh plugin --profile default add @deepseek-ai/dsh-mcp-client
   ```
2. Generate the Cordis patch YAML for `$DSH_HOME/profiles/<profile>/cordis.patch.yml`:
   ```bash
   lab --root /path/to/project setup-client deepseek-harness --transport http --url http://127.0.0.1:8765/mcp
   ```
3. Verify with `dsh --profile <profile> --dump-config`.

---

## 6. Claude Code / Cursor / Any Standard MCP Client

```bash
lab --root /path/to/project setup-client claude-code --transport stdio
lab --root /path/to/project setup-client cursor --transport stdio
lab --root /path/to/project setup-client generic --transport http --url http://127.0.0.1:8765/mcp
```

---

## 7. Cross-Machine Auto-Reconcile & >20 MB Streaming Evidence Push / 跨机自动上报与 >20 MB 原始件补传

When Laptop A finishes a batch and a central server runs `research-ledger-mcp --transport http`:

```bash
# On Laptop A: scan evidence/runs/**/run_manifest.json, auto-upload <=20MB artifacts,
# register >20MB artifacts as local_only with precomputed summary + SHA-256, and record batches
lab --root /path/to/laptop-a reconcile \
  --remote http://your-server:8765/mcp \
  --token "$RESEARCH_LEDGER_TOKEN" \
  --source-host laptop-A

# On Laptop A (on demand): stream a >20MB raw artifact to central storage via PUT /evidence/<id>/upload
lab --root /path/to/laptop-a evidence push <evidence_id> /path/to/raw_trace.jsonl \
  --remote http://your-server:8765/mcp \
  --token "$RESEARCH_LEDGER_TOKEN"
```

- **Immutable Versioning**: Registering updated bytes for an existing evidence ID requires `--new-version` (mints `ev://<id>@v2` while preserving the original `ev://<id>`).
- **Scoped Review Export**: `lab export --out ./pack --mode formal --pools suite-a --visibility public` packages only allowed-visibility in-scope artifacts from content-addressed storage, verifies every `ev://` link and SHA-256 in a staging directory, and publishes atomically.

---

## 8. Local Browser Windows (WorkBuddy / TraeWork / Desktop Browsers) & Optional Research Review

For desktop clients without native MCP Apps panes — or when you want a large browser window for retrospective review — launch the loopback-only (`127.0.0.1`) B+C local service on demand:

```bash
# Field Notes local browser window (reuse or cold-start on demand)
lab --root /path/to/project note ui --open
lab --root /path/to/project note ui --create-launcher /path/to/shortcuts

# Research Review optional read-only browser window (independent of Field Notes)
lab --root /path/to/project review-ui --open
lab --root /path/to/project review-ui --create-launcher /path/to/shortcuts
```

- **WorkBuddy Desktop**: Open the right sidebar → new tab → browser, and paste the printed `http://127.0.0.1:<port>/` address.
- **TraeWork Desktop**: Open the top-right tool panel → browser tab, and visit the local loopback URL.
- **Independent Antigravity Plugin (Research Review)**: Copy `plugins/antigravity/research-ledger-review/` or run `lab --root /path/to/project setup-client antigravity --mode review-only --out-dir ~/.gemini/config/plugins/research-ledger-review`. See [RESEARCH_REVIEW.md](RESEARCH_REVIEW.md).

## 9. 客户端验收范围与接口依据

运行 `lab --root /path/to/project setup-client codex --mode full --with-review` 可生成同时包含核心、笔记和复盘的本地配置。也可以分别注册 `core`、`notes-only`、`review-only`，三者使用不同服务名。升级旧配置时先核对已有同名服务，避免重复注册。HTTP 的项目、语言和扩展由远端服务启动参数决定。客户端只连接指定 URL，独立部署的服务需要各自的 URL。

三个界面在没有宿主主题时默认日间模式。宿主明确要求深色时跟随宿主。本机笔记与复盘窗口可手动切换。决策卡仅在核心服务中提供，浏览器服务不包含审批功能。需要独立人类凭据的操作可通过 `lab review` 完成。

| 目标与接口依据 | 已实现 | 仍需在客户端验收 |
| --- | --- | --- |
| [Antigravity App](https://antigravity.google/docs/mcp-apps/) | 三个面板声明 aux_pane 和 global。HTTP 插件通过[插件变量](https://antigravity.google/docs/build-plugins/)接收令牌。 | 刷新工具列表，分别从侧窗格和全局入口打开，核对旧版插件缓存与权限。 |
| [OpenAI 桌面扩展](https://github.com/openai/mcp-extensions/blob/main/docs/spec.md) 与 [Codex CLI](https://developers.openai.com/codex/mcp/) | 声明 thread 和 global，CLI 生成 TOML。 | 普通本地 MCP 注册后分别检查两个入口。宿主不显示入口时，笔记和复盘使用本地浏览器。 |
| [WorkBuddy 桌面](https://www.codebuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Right-Sidebar) | 右侧浏览器访问本机地址，无需让 AI 控制浏览器。 | 从首页和已有会话分别保存、关闭、重开。 |
| [CodeBuddy Code Web UI](https://www.codebuddy.cn/docs/cli/mcp-apps) | 标准 MCP Apps 资源、握手和反向工具请求。 | 检查首次调用是否需要模型、分桶授权、拒绝保存后草稿保留及重试。独立桌面壳另测。 |
| [TraeWork 桌面](https://docs.trae.cn/work_trae-work-web-and-desktop-quickstart) | 本地任务使用工具面板浏览器。[TRAE IDE 配置](https://docs.trae.cn/ide_add-mcp-servers)单独提供。 | 记录客户端版本和本机回环地址是否可达，云端和移动端不在此范围。 |

原生面板测试时，用空参数打开，核对笔记仅加载分桶，主动查看才读取正文。只填摘录应保存到未分类，下一条不应继承上次选择。原始提问和保存意图分别保留，推测不写回原文。跨入口应能在同一项目查看，复盘不读取现场笔记。

### 远端凭据

- [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md) 使用 `expandTemplates: true`，需要可用的 credentials provider。使用与宿主版本兼容的插件。
- [Cursor](https://cursor.com/docs/context/mcp) 使用 `${env:RESEARCH_LEDGER_TOKEN}`，[Claude Code](https://code.claude.com/docs/en/mcp) 和 CodeBuddy Code 使用 `${RESEARCH_LEDGER_TOKEN}`。Codex 使用 `bearer_token_env_var`。
- TRAE 和 WorkBuddy 的 HTTP 模板中，`<AGENT_TOKEN>` 是待填写的标记。仅在私人设置中配置代理凭据，勿写入共享仓库。通用模板的变量展开能力需按宿主确认。

自动化测试覆盖配置生成、模拟宿主、权限拒绝与本机服务。通过这些检查不能保证桌面客户端显示入口。

---

## 10. Multi-Project Ledger Binding & Session Isolation / 多项目绑定与会话隔离

To prevent cross-project mix-writes when a single installed plugin serves multiple repositories or conversations, Research Ledger supports **explicit multi-project binding mode** (`research-ledger-mcp --multi-project`).

### Core Isolation Guarantees
1. **Unbound = Hard Stop**: In `--multi-project` mode, no ledger is bound by default. Any read/write tool call without an explicit binding returns `LEDGER_UNBOUND` (`-32010`) before touching any SQLite DB or note file.
2. **No Global Current Project**: Switching ledgers in Window A or Session A never alters Window B or Session B.
3. **Workspace by default**. Confirm the host workspace or enter one manually. Session-only binding requires a reliable host session ID. In-memory window isolation remains available to legacy clients.
4. **No Agent Self-Binding (Safe `binding_resume` Only)**: Autonomous agents are blocked (`403 Forbidden`) from calling `binding_select` / `binding_unbind` / `binding_create_ledger`. In a new conversation inside an already-anchored project workspace, an agent may call `binding_resume(workspace_path)` to automatically resume the user-approved archive (via `.research-ledger.json` `project_uuid` anchor, same-directory `.research-lab`, or local `workspace_bindings`) — it can never create archives, bind unanchored folders, or hijack an already-bound conversation.
5. **Private registry**. The registry stays in local `bindings.json`. Workspace confirmation writes a portable `.research-ledger.json` anchor in the chosen workspace.

For a new workspace association with explicit user consent, use the local CLI sharing the MCP registry. Running `lab bind create --workspace "." --ledger "./research-archive" --name "Study" --profile academic-research --lang en` initializes the archive and anchors the original workspace. If the server uses a custom registry, add `--bindings-dir PATH` between `bind` and `create`. Resume from the workspace and check the returned UUID against `get_current_status`. If activation fails, open the existing archive through the panel before attempting further writes.

### Official Client Context & Binding Matrix

| Client / Transport | Reliable Project-Level Config | Official Session / Workspace Context | Recommended Mode |
| --- | --- | --- | --- |
| **Codex Desktop / CLI (Local Plugin)** | Optional (`.codex/config.toml` per repo) | `_meta["openai/session"]` is optional and not guaranteed on every call; never assumed present | Default plugin uses `--multi-project` with workspace selected by default and session available when supported |
| **Streamable HTTP (`2025-03-26`)** | Server startup (`--root` or `--multi-project`) | Standard `Mcp-Session-Id` header per initialized client session | Supports strict per-`Mcp-Session-Id` session binding in `--multi-project` mode |
| **Claude Code / Cursor / TRAE IDE / CodeBuddy Code** | Native project-level `.mcp.json` / `.cursor/mcp.json` / `.trae/mcp.json` | Standard MCP `roots` (deprecated in mid-2026 spec; optional suggestion only, never auto-writes) | Project-level `--root /path/to/ledger` OR user-level `--multi-project` with explicit picker / `lab bind` |
| **Antigravity** | Native plugin under `~/.gemini/config/plugins/<name>/` (auto-discovered, zero `config.json` hand-edits, zero hooks) | Official `_meta["antigravity.google/conversation_id"]` enables strict per-conversation (`仅当前会话`) binding in conversation `aux_pane` / inline views; views without a conversation ID disable session-only binding | Recommended: `--multi-project` (default in `plugins/antigravity/*`); `--root` only for single-repo dedicated install |
| **WorkBuddy / TraeWork (Local Browser)** | Bound per loopback instance (`project_id` verified on every request) | Dedicated `127.0.0.1` service per project root via `lab --root <dir> note ui` / `review-ui` | Already project-isolated by `project_id` |
| **DeepSeek Harness (`dsh`)** | Profile-scoped `cordis.patch.yml` | No assumed session ID; relies on explicit URL / `Mcp-Session-Id` | Dedicated HTTP server per project or `--multi-project` with `Mcp-Session-Id` |

### CLI Binding Management (`lab bind`)

```bash
# Register existing ledger folders into the user-local picker (never modifies the ledger folder)
lab bind add /path/to/project-a
lab bind add /path/to/project-b

# Inspect user-local registry and bindings
lab bind list
lab bind status

# Optional: bind a workspace directory (add --inherit only if new sessions in that workspace should auto-inherit)
lab bind workspace /path/to/workspace --ledger /path/to/project-a --inherit
lab bind clear-workspace /path/to/workspace
```

## Offline diagnostics

Available since 0.5.0. Run these commands in the environment serving the ledger. No archive is required. These checks never install an update.

- `lab version` shows the loaded path and interpreter, revision when available, runtime, distribution metadata, local MCP, protocol, schema, plugin and skill templates. The Python package, plugins and bundled skills use version 0.6.0. Paths are local information.
- `lab doctor` reads local metadata and Codex defaults offline. It reports differences without printing paths, endpoints or credentials. Repeat `--config file.toml` or `--config file.json` and `--plugin plugin.json` as needed. `--skills-dir DIR` points to the parent of individual skill folders. An identical command and arguments or URL can indicate duplicate registration. Compare intentional differences manually.
- `lab doctor --service-report snapshot.json` accepts saved JSON-RPC responses under keys `initialize` and `tools/list`, each including its result object. Use a local copy without secrets. This describes the captured service only. Missing review tools may reflect the selected mode or role.
- Only run `lab update --check` when the user explicitly requests an online check. It contacts the official GitHub latest release endpoint, with redirects disabled. Timeout, invalid source or unrecognized stable tags return unknown. The release excerpt is untrusted text. Verify compatibility from the linked notes.

### 升级及回退

1. 在实际服务环境记录 lab version 与 lab doctor 结果。备份旧 wheel 或源码、客户端配置及定制技能。记录项目 UUID、序号、事件和证据哈希。多个元数据版本可能来自源码构建目录，先核实加载路径。
2. 先在独立环境验证发布包。可编辑安装核对源码修订，远程服务由部署方升级。重新生成插件至新目录，对比 Skill 和 references 后再切换。不要把开发版当作稳定版。
3. 重启服务，在新会话核对版本、工具能力和档案身份。出现异常时切回旧程序和配置，核对 UUID、原始事件前缀及证据哈希。不要重新建档或覆盖当前档案。回退旧程序也会失去新版本的权限修复。
