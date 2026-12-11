# Multi-Client Setup Guide / 多客户端接入指南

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

## 1. Antigravity (Core Plugin + Optional Field Notes Extension)

Antigravity supports bundling Skills, Rules, MCP servers, and interactive MCP Apps (`text/html;profile=mcp-app`) in separate plugin directories:

- **Core Research Ledger** (`plugins/antigravity/research-ledger/`, `--mode core` — default):
  ```bash
  lab --root /path/to/project setup-client antigravity --lang zh --mode core \
    --out-dir ~/.gemini/config/plugins/research-ledger
  ```
- **Optional Field Notes Extension** (`plugins/antigravity/research-ledger-field-notes/`, install only if needed):
  ```bash
  lab --root /path/to/project setup-client antigravity --lang zh --mode notes-only \
    --out-dir ~/.gemini/config/plugins/research-ledger-field-notes
  ```
- Or bundle both into a single MCP server via `--with-notes` (`--mode full`).
- Open **Proposal Review** (and **Field Notes** if installed) from the side pane `+` menu or sidebar.

---

## 2. OpenAI Codex CLI (`~/.codex/config.toml` or `.codex/config.toml`)

Codex natively reads `AGENTS.md` at the repository root. Generate the TOML snippet:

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
disabled_tools = ["approve_proposal", "dismiss_proposal"]
```

For human approvals in CLI workflows, run `lab --root /path/to/project review` (or `lab review --remote <url>`).

---

## 3. TRAE IDE (`~/.trae/mcp.json` or `<project>/.trae/mcp.json`)

```bash
lab --root /path/to/project setup-client trae --transport stdio
```

Paste the generated JSON into `~/.trae/mcp.json` or `<project>/.trae/mcp.json` (enable **Project MCP** in TRAE Settings > MCP).

---

## 4. WorkBuddy (`~/.workbuddy/mcp.json` or `<workspace>/.workbuddy/mcp.json`)

WorkBuddy supports both `stdio` and Streamable HTTP (`"type": "http"`):

```bash
lab --root /path/to/project setup-client workbuddy --transport stdio
lab --root /path/to/project setup-client workbuddy --transport http --url http://127.0.0.1:8765/mcp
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
