# Research Ledger Workspace Guardrails

- **Verify Research Archive Identity First**. Check binding_status and project UUID. If unbound, use binding_resume only for the requested workspace. Never guess, switch silently or overwrite existing files.
- Consult current progress and relevant discussions. Use the research-ledger skill for operations and history as needed.
- Keep generated views read-only and history append-only. Use relative paths or ev://. Preserve failed runs and evidence.
- In personal-dev record runs via record_batch or reconcile. Reserve record_claim for key findings.
- Never self-approve. Cite only citable or citable_restricted with its boundary. Only users confirm merges and authorize releases.
