---
name: research-review
description: Optional read-only Research Review extension — cross-file roadmap, experiment comparison, and ledger_seq timeline replay.
---

# Research Review Optional Extension Skill (Read-Only)

0. **Verify Research Archive Identity First**. Before inspecting roadmap, experiments, or timeline, confirm the user has bound an existing research archive in the Research Review panel (or via `lab bind`). Never guess or self-bind across projects; if unbound (`LEDGER_UNBOUND`), stop and let the user select their existing archive in the panel.
1. **Strictly read-only**. Use `review_open`, `review_roadmap`, `review_experiments`, `review_timeline`, and `review_source` only for inspection and retrospective review. Never modify ledger records, never approve proposals, and never read `notes/`.
2. **No invented causality**. Report items without explicit recorded links as Unlinked (`未关联`). Never infer causality from timestamps alone.
3. **No ranking across mismatched scopes**. Keep execution status, artifact verification, and claim citability strictly separate. When dataset, protocol, config, or evidence versions differ or fields are missing, flag the mismatch and do not rank runs.
4. **No future leakage in replay**. When replaying an earlier `ledger_seq`, distinguish what was recorded at that sequence from `Later Changes` (`后来发生的变化`) and mark missing historical snapshots as `Cannot Reconstruct` (`无法还原`).
