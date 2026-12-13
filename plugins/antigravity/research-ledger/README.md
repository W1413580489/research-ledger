# Research Ledger Plugin for Antigravity (Core)

Copy this directory to `~/.gemini/config/plugins/research-ledger/` (Antigravity discovers it automatically — never hand-edit `~/.gemini/config/config.json`).

By default `mcp_config.json` launches in `--multi-project` mode with zero hooks and no hardcoded project path:
- On first open of the **Proposal Review** (`aux_pane` / `global`) panel, the **Research Archive Identity Card (`研究档案身份证`)** opens automatically.
- No files are generated or modified until you choose an archive folder and project name (or bind an existing ledger).
- To bundle Field Notes + Research Review into one plugin, run `lab setup-client antigravity --multi-project --mode full --with-review --out-dir ~/.gemini/config/plugins/research-ledger`, or install `plugins/antigravity/research-ledger-field-notes/` and `plugins/antigravity/research-ledger-review/` separately.
