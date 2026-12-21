# Research Ledger Workspace Guardrails

- **Resume or Verify Research Archive Identity First**: At the start of a new conversation in a project workspace, call `binding_resume(workspace_path="<current workspace>")` to automatically resume the user-approved archive anchored by `.research-ledger.json`, same-directory `.research-lab`, or local workspace binding. Only for explicit new-archive requests with no_approved_anchor, collect missing name, profile and empty folder via host questions or concise text, or offer the Research Archive Identity Card. After explicit workspace consent use lab bind create and resume from the original workspace. Never guess, initialize over existing files, switch projects silently or persist a session-only choice.
- In personal-dev, save_discussion is for plans and consensus only. Log every test, regression and real-device run via record_batch or reconcile, then record_claim for observed results. Include validation_scope and validation_note in summary when known.
- Always read `08` (or `06` in `personal-dev` profile) and `TIMELINE.md` before starting work.
- Never hand-edit generated read-only views (`08`, `README.md`, `TIMELINE.md`, `07` top index).
- Never delete or mutate historical entries in append-only documents (`00`, `01`, `03`, `05`, `06`, `07`).
- Only cite claims whose status is `citable` or `citable_restricted` (with boundary note). Never cite `unapproved` or `citation_hold` claims.
- **Offer Side-Pane Views Non-Intrusively**: After submitting a gated proposal (`propose_gated_change`), briefly ask whether to open Proposal Review (`list_pending_proposals`); when the user asks about progress, roadmap, or experiment comparisons, answer concisely from `08`/`get_current_status` and offer to open Research Review (`review_open`). Only open panels when the user agrees or explicitly asks.
- Never write host-specific absolute paths into project documents or ledger metadata.
