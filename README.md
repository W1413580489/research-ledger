# Research Ledger

**Pick up an experiment where another agent left off.** Check which runs finished, trace a number back to its evidence, and see which claims are ready to cite.

[中文文档](README_ZH.md) · [Quick start](#quick-start) · [Client setup](docs/CLIENT_SETUP.md) · [Glossary](docs/GLOSSARY.md) · [Existing projects](docs/MIGRATION.md)

![From experiment design to a human citation decision](docs/images/lifecycle-flow-en.svg)

**0.4.0** · Python 3.11+ · Standard library at runtime · [PolyForm Noncommercial 1.0.0](LICENSE)

## What does the next agent see?

An agent checks two sets of predictions against the same 12 labels. One matches 6 labels, the other 8. The next day, you open a different client and ask, “Can I put these results in my paper?”

![The experiments table shows two finished runs pending verification, with unapproved claims](docs/images/experiments-en.png)

**Not yet.** Both runs finished. Their artifacts still need verification and neither claim has been approved. The next agent can retrieve the outputs and explain what remains to be checked. Only `citable` claims can be cited directly. Include the boundary note when using a `citable_restricted` claim.

> Screenshots show the 0.4.0 MCP panels with synthetic data. The counts illustrate the workflow.

## Quick start

From the repository root, use a dedicated Python environment so that `python`, `lab` and `research-ledger-mcp` resolve to the same installation.

```bash
python -m pip install .
python examples/run_demo.py
```

The demo creates both research and engineering archives in temporary storage. Choose one of the following ways to get started.

### Codex local plugin

```bash
python plugins/codex/build_local.py --output ../ledger-market --lang en
codex plugin marketplace add ../ledger-market
codex plugin add research-ledger@ledger-local
codex plugin list --marketplace ledger-local --json
```

Check the plugin in a fresh session. Keep the generated marketplace local because it contains the executable path. Avoid loading the same server through a second MCP connection. [Installation and removal](plugins/codex/README.md)

### Antigravity full bundle

```bash
lab setup-client antigravity --multi-project --mode full --with-review --lang en --out-dir ~/.gemini/config/plugins/research-ledger
```

Start in a new directory or back up existing settings before upgrading. The full bundle shares the three skills and panels with Codex. You can also install [Core](plugins/antigravity/research-ledger), [Field Notes](plugins/antigravity/research-ledger-field-notes) and [Research Review](plugins/antigravity/research-ledger-review) separately.

### Local CLI

Choose a new empty directory. For an existing archive, skip initialization and check the project name and UUID with `status`. Initializing in a source directory can overwrite its README and AGENTS files.

```bash
lab --root ./my-study init --name "Color pilot" --objective "Check label matches" --plan "Compare two predictions" --lang en
lab --root ./my-study status
lab --root ./my-study draft-plan --schema
lab --root ./my-study call review_experiments
```

[Five-minute tutorial](docs/TUTORIAL.md) · [Manifest and JSON examples](src/research_ledger/data/templates/references/examples.md) · [Tool parameters](src/research_ledger/data/templates/references/tools.md)

## Choose an archive and a binding scope

In multi-project mode, open a panel and select an existing archive or supply an empty folder, project name and profile. Start with **08 Current Progress** for research or **06 Current Progress** for engineering. You can add objectives and plans later.

| Scope | When to use it | What carries over |
| --- | --- | --- |
| Window | Inspect separate projects side by side | This panel only |
| Session | Keep working in the same conversation | Requires a reliable session identifier from the host |
| Workspace | Resume in another conversation | After user confirmation, `binding_resume` checks the anchor or local binding |

Leave the separate workspace path blank to use the selected folder as the workspace and keep the archive in a review subdirectory. The `.research-ledger.json` anchor identifies the project. On another machine, register the same archive there or connect to the same service.

![Codex, Antigravity and the CLI connect to a shared archive](docs/images/architecture-overview-en.svg)

## Three panels for three questions

### Research Review · What did we know at the time?

The roadmap shows approved plans and their explicitly linked descendants. Independent drafts appear under **Unlinked**. Their runs remain available in Experiments. Use the timeline to separate evidence available at a given point from later changes.

![Timeline replay at event 5 with two batch records and project initialization](docs/images/timeline-en.png)

The latest ledger sequence is 6. The last milestone is 5 because event 6 registered a metric. The panel and `TIMELINE.md` share the same milestone criteria. Routine claim registrations and draft edits can advance the ledger without adding a milestone. [Review and comparability](docs/RESEARCH_REVIEW.md)

### Field Notes · What should we investigate later?

Ask the agent to save an excerpt verbatim. Unless you select a bucket, it goes to **Unclassified**. Research Review does not read note bodies. [Field Notes guide](docs/FIELD_NOTES.md)

![Field Notes buckets with one unclassified note](docs/images/field-notes-preview-en.png)

### Proposal Review · What needs a human decision?

Changing objectives, freezing datasets or protocols, approving plans and adjudicating claims require authorization. Agents can propose a change and check its status. A human can review it with `lab --root ./my-study review --gui` or `lab --root ./my-study review`. Some panel prompts are bilingual or in Chinese.

![A pending pilot proposal in the read-only agent panel](docs/images/workflow-preview-en.png)

## Requests to try

> Resume this workspace and verify the archive identity. Read the progress report and timeline. List batches with missing evidence and claims I cannot cite. Keep this read-only.

> Compare both prediction sets within the authorized pilot. Keep the input version, script and row-level outputs. Record each run and metric, then submit the design for my review. Leave approval to me.

| Skill | Responsibility | Reference |
| --- | --- | --- |
| [research-ledger](src/research_ledger/data/templates/SKILL.md) | Resume, draft plans, record batches and claims, reconcile and hand off | [Workflow](src/research_ledger/data/templates/references/workflow.md) · [Relationships](src/research_ledger/data/templates/references/relationships.md) |
| [field-notes](src/research_ledger/data/templates/field-notes.md) | Capture, retrieve and organize excerpts | [Field Notes](docs/FIELD_NOTES.md) |
| [research-review](src/research_ledger/data/templates/research-review.md) | Inspect history, compare runs and trace sources | [Troubleshooting](src/research_ledger/data/templates/references/troubleshooting.md) |

## Evidence and handoff

- **Run manifests.** Place each `run_manifest.json` and its artifacts under `evidence/runs/<batch_id>/`. Check the scan scope before running `lab --root ./my-study reconcile`. Put output metrics in `summary.results` so the comparison view can distinguish them from configuration parameters.
- **Evidence versions.** Reference registered files through `ev://` and verify contents with SHA-256. By default, files above 20 MiB are registered with a summary and checksum. Other machines may lack access to a `local_only` artifact.
- **Handoff.** Run `lab --root ./my-study render` to refresh generated views. Check pending decisions and citation restrictions before exporting with `lab --root ./my-study export --out ./review-pack --mode formal --visibility public`.
- **Multiple clients.** Choose Git main or a central MCP server as the authoritative ledger. See [client setup](docs/CLIENT_SETUP.md) for remote authentication, roles, TRAE, WorkBuddy, DeepSeek Harness, Claude Code and Cursor.

<details>
<summary>Research profile files and write rules</summary>

| File / Directory | Purpose | Write Rule |
| --- | --- | --- |
| `AGENTS.md` | Multi-agent operating rules, guardrails, and handoff checklist | Fixed Spec |
| `README.md` | Navigation index, verified relative links, and registered evidence overview | Generated (Read-Only) |
| `TIMELINE.md` | Chronological milestone and evolution timeline across all phases | Generated (Read-Only) |
| `00-research-plan.md` | Initial project roadmap, milestones, and approved scope revisions | Append-Only *(active pointer gated)* |
| `01-core-objectives.md` | Core research questions, hypotheses, and explanation boundaries | Append-Only *(active pointer gated)* |
| `02-related-literature.md` | Literature notes, method comparisons, and citation traceability | Working (Writable) |
| `03-datasets-and-preprocessing.md` | Frozen dataset manifests, inclusion/exclusion rules, SHA-256 versions & isolation | Append-Only *(version switch gated)* |
| `04-planned-experiments.md` | Draft ideas (`working_writable`) + frozen specs with pre-registered thresholds (`append_only` forks) | Sectioned *(freeze gated)* |
| `05-completed-experiments.md` | Objective run ledger separating Batch (`execution`/`verification`) from Claim citability | Append-Only |
| `06-failures-and-negative-findings.md` | Tech failures, neutral below-threshold review items, validity downgrades & abandoned routes | Append-Only *(linked to `05`)* |
| `07-key-decisions.md` | Auto-generated status index at top + append-only decision body below (zero double-approval) | Hybrid *(Index Read-Only + Body Append-Only)* |
| `08-current-progress.md` | **Single active entry point**: `ledger_seq`, active versions, scoped conflicts, citable & held claims | Generated (Read-Only) |
| `appendices/` | Optional project-specific documents (method naming tables, protocols, independent audits) | Optional |
| `evidence/` | Run manifests and artifacts | Register changed content as a new version |

</details>

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
lab glossary
```

The [vocabulary source](src/research_ledger/data/vocab.json) separates machine enums from display terms. Keep the [generated glossary](docs/GLOSSARY.md) in sync. See [LICENSE](LICENSE) for terms.
