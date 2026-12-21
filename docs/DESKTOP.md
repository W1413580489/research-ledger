# WorkBuddy and TraeWork desktop preview

Use the preview ZIP built from this revision for your client. Older installers may require an existing archive. Verify SHA256SUMS, extract into a stable private folder and open a terminal there. Use Python 3.11+ with venv and ensurepip. On Windows, replace python3 with py -3.12.

~~~sh
python3 install.py install
python3 install.py check
~~~

The default multi-project installation creates .runtime and local-mcp.json without creating a project or modifying client settings. The check probes the installed stdio server and tool list. In multi-project mode it checks the unbound state with an isolated registry.

**For one existing archive**, use the following installation command instead. The legacy positional path is also supported.

~~~sh
python3 install.py install --fixed-root "/absolute/path/to/ledger"
~~~

1. Import the contents of local-mcp.json into a WorkBuddy custom connector or the TraeWork local MCP manual configuration. Keep machine-specific paths private. Reimport and restart the connector after changing modes.
2. Upload the inner research-ledger.zip skill. Field Notes and Research Review are optional. Keep the outer kit on your computer.
3. In a test workspace, ask “Create an engineering archive for this project.” Provide the name, template, empty destination and binding preference in the available question UI or by text. The identity card requires an MCP Apps host. Native prompts and client import remain unverified in both desktop clients.
4. Reopen the original workspace and verify the project name and UUID. For an existing archive, resume it without creating another. Session-only binding needs a reliable host session ID.

If the host cannot run lab, use the CLI printed at installation. This example creates a new archive and persists a workspace anchor. Replace both paths and check that the workspace exists and the destination is new or empty. On Windows PowerShell use .\.runtime\Scripts\lab.exe instead of .runtime/bin/lab.

~~~sh
.runtime/bin/lab bind create --workspace "/path/to/code" --ledger "/path/to/code/project-archive" --name "Demo" --profile personal-dev --lang en
~~~

If the host cannot supply a session, panel or matching workspace and reports no_session_or_window_context, you can explicitly reinstall with --fixed-root pointing to the existing archive subfolder. Avoid persistent configuration for temporary access.

To upgrade, extract a new kit separately and keep the previous folder until verification succeeds. To uninstall, disable and remove the connector and skills, stop the service and run python3 install.py uninstall. The environment, config and projects remain on disk.
