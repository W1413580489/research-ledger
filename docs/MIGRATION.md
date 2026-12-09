# Adopting Research Ledger in an Existing Project / 存量项目无痛接入指南

Most researchers and developers adopt this tool mid-project rather than on Day 1. Follow these 4 non-destructive steps:

1. **Initialize metadata without deleting existing files**:
   Run `lab --root <existing-dir> init --name "..." --objective "..." --plan "..."` (existing `00~07` markdown files are preserved and never overwritten).
2. **Archive legacy milestones as history backfills (zero approval friction)**:
   Use `lab backfill --doc-id 00 --title "..." --body "..." --source "appendices/legacy-plan.md"` to register historical context without altering active pointers.
3. **Register existing evidence cleanly**:
   Move immutable reports/manifests under `evidence/runs/` and register them via `lab evidence register` (files `<= 20 MB` auto-host; larger raw archives register as `local_only` with a summary JSON). Replace any host-specific absolute paths (`D:/...`, `/Users/...`) with relative paths or `ev://` URIs.
4. **Verify health**:
   Run `lab render` and `lab merge-check` to verify zero broken links, zero absolute paths, and valid read-only view signatures.
