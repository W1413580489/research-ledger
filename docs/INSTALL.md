# Client installation · 客户端安装

Python 3.11+. Use one client command per host. Codex requires a CLI that supports `codex plugin`. Antigravity uses the standard user plugin directory.

New Codex and Antigravity installs use core. Add --mode full for Field Notes and Research Review. Managed upgrades keep the installed mode unless explicitly changed. Existing archive rules are preserved. Compare AGENTS.md with a fresh archive of the same profile before merging any changes. Reuse one status response for identity and progress, consult history as needed, and keep custom protections.

Codex 和 Antigravity 新装默认 core，需笔记和复盘时追加 --mode full。已有托管安装保留原模式，可用 lab upgrade codex --mode core 切换，Antigravity 替换客户端名即可。旧档案无需迁移。若 AGENTS.md 仍强制读完整时间线或逐项登记普通结果，可对照同模板新档案手动合并：复用一次状态响应核对身份和进度，历史按需查，普通回归保留批次、摘要与证据。保留自定义约束、权限和引用边界。

Desktop kits and self-upload bundles retain all three skills. For a minimal manual configuration use lab setup-client with --mode core.

## GitHub release

```sh
python -m pip install -U https://github.com/W1413580489/research-ledger/releases/download/v0.8.0/research_ledger-0.8.0-py3-none-any.whl
lab install codex --lang zh
# or
lab install antigravity --lang zh
```

Use a persistent environment. For 0.8.0 use the GitHub wheel above without --uv. PyPI and uvx may still serve a previous version. The plugin references that interpreter. From source, replace the first command with `python -m pip install -U .`.

## One command with uv · 从 PyPI 一行安装

Choose one line to install from [PyPI](https://pypi.org/project/research-ledger/).

```sh
uvx --from research-ledger lab install codex --uv --lang zh
uvx --from research-ledger lab install antigravity --uv --lang zh
```

Keep uv installed. The plugin calls uv with a pinned version so a cleared uvx cache can be rebuilt. For English omit `--lang zh`. For the standalone server use `uvx research-ledger` (stdio, explicit project binding). This does not install client skills.

## Maintenance · 维护

Upgrade the package first, then run `lab upgrade codex` or `lab upgrade antigravity`. With uvx rerun the one-line setup with `uvx --refresh` in place of `uvx`. Restart the host. Run `lab version` and use [diagnostics](CLIENT_SETUP.md#offline-diagnostics) with the generated configuration. The installer checks generated files, not an active host session.

Run `lab uninstall codex` or `lab uninstall antigravity` before removing the package. For uvx use `uvx --from research-ledger lab uninstall codex` or substitute antigravity. Backups under `~/.research-ledger/backups` may contain private settings. Keep them local. An existing unmanaged directory or a conflicting ledger-local marketplace requires manual migration. Check for older standalone MCP registrations before enabling the plugin.

安装后重启客户端，首次建档仍需本人选择工作区。升级前先更新 Python 包，再执行对应的 upgrade 命令。卸载只移除受管插件，保留账本和备份。旧版手动安装请先备份，取消旧注册并移走旧插件目录，再运行安装命令。
