# Research Review Optional Extension for Antigravity (Read-Only)

Install this plugin independently on top of Research Ledger Core — it does **not** require Field Notes and never reads `notes/` or writes to the ledger.

Copy this directory to `~/.gemini/config/plugins/research-ledger-review/` (Antigravity discovers it automatically — never hand-edit `~/.gemini/config/config.json`). By default `mcp_config.json` uses `--multi-project --mode review-only` and only lets you bind an **existing** initialized archive (strictly read-only), or run `lab --root <dir> review-ui --open` for a large local browser window.
