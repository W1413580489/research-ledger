# Adopting Research Ledger in an existing project / 存量项目接入指南

Keep your existing project intact. Initialize a separate empty archive directory. Initialization generates files including `AGENTS.md`, `README.md` and `TIMELINE.md`, which can overwrite files with the same names in the chosen folder.

请在独立的空目录中建档，避免覆盖项目已有的说明文件。若已建档，先核对名称和 UUID，跳过初始化。原始材料保留在原处，只复制获准归档的文件。

1. Create a new archive only if one does not already exist. For example, run `lab --root ./review-archive init --name "Pilot" --objective "Evaluate the baseline" --plan "Reproduce prior runs"`. Check `lab --root ./review-archive status`. Run the remaining commands inside that archive.
2. Copy the approved historical plan to `appendices/legacy-plan.md`. Record its provenance with `lab backfill --doc-id 00 --title "Prior plan" --body "Historical context" --source "appendices/legacy-plan.md"`. Historical entries leave active pointers unchanged.
3. Register individual files via `lab evidence register --help`. For batches, follow the [manifest example](../src/research_ledger/data/templates/references/examples.md) and check the files in `evidence/runs/` before running `lab reconcile`. Verify the returned evidence URIs, checksums and availability. Use relative paths or `ev://` links.
4. Run `lab render` and review the current progress and timeline. Use `lab merge-check` for Git validation where applicable. Rebuilding from Git is a separate recovery operation. Only rebuild after confirming the authoritative history includes the events you need.
