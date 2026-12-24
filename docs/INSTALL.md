# Client installation · 客户端安装

Python 3.11+. Use one client command per host. Codex requires a CLI that supports `codex plugin`. Antigravity uses the standard user plugin directory.

## GitHub release

```sh
python -m pip install -U https://github.com/W1413580489/research-ledger/releases/download/v0.6.0/research_ledger-0.6.0-py3-none-any.whl
lab install codex --lang zh
# or
lab install antigravity --lang zh
```

Use a persistent environment. The plugin references that interpreter. From source, replace the first command with `python -m pip install -U .`.

## One command with uv · PyPI 上架后可用

Check [PyPI](https://pypi.org/project/research-ledger/) for the release first. Choose one line.

```sh
uvx --from research-ledger lab install codex --uv --lang zh
uvx --from research-ledger lab install antigravity --uv --lang zh
```

Keep uv installed. The plugin calls uv with a pinned version so a cleared uvx cache can be rebuilt. For English omit `--lang zh`. For the standalone server use `uvx research-ledger` (stdio, explicit project binding). This does not install client skills.

## Maintenance · 维护

Upgrade the package first, then run `lab upgrade codex` or `lab upgrade antigravity`. With uvx rerun the one-line setup with `uvx --refresh` in place of `uvx`. Restart the host. Run `lab version` and use [diagnostics](CLIENT_SETUP.md#offline-diagnostics) with the generated configuration. The installer checks generated files, not an active host session.

Run `lab uninstall codex` or `lab uninstall antigravity` before removing the package. For uvx use `uvx --from research-ledger lab uninstall codex` or substitute antigravity. Backups under `~/.research-ledger/backups` may contain private settings. Keep them local. An existing unmanaged directory or a conflicting ledger-local marketplace requires manual migration. Check for older standalone MCP registrations before enabling the plugin.

安装后重启客户端，首次建档仍需本人选择工作区。升级前先更新 Python 包，再执行对应的 upgrade 命令。卸载只移除受管插件，保留账本和备份。旧版手动安装请先备份，取消旧注册并移走旧插件目录，再运行安装命令。
