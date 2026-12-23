# Research Ledger — 5-Minute Tutorial

> A practical, scenario-driven walkthrough covering a real day of multi-agent work: **Part 1: Core Research Ledger** and **Part 2: Optional Field Notes Extension**.

---

> On development builds, check `lab --root ./my-study call review_timeline --schema` for grouped support before using the [grouped index](RESEARCH_REVIEW.md#grouped-timeline-index). In the panel, expand Tasks or Groups, search by batch, date or #sequence and select a run to replay. Counts cover the entire group. All events restores the original timeline. Older versions retain normal replay. Do not reinitialize an archive.

Check `lab --root ./my-study call record_batch --schema` for `summary.timeline_group`. For a development goal, separate builds, regressions and device checks into groups. For a research question, group by experimental design. Use a fresh `batch_id` for each seed, replicate and retry, with its own configuration, status, versions and evidence. Before recording, [look up and reuse groups](GROUPS.md) by plan. The server assigns new IDs.

Use [History preview](RESEARCH_REVIEW.md#history-preview) for older runs. Linking and undo require local confirmation.

Development builds support `lab version` and offline `lab doctor`. Only `lab update --check` queries GitHub. [Upgrade and rollback](CLIENT_SETUP.md#offline-diagnostics)

Open [Handoff](RESEARCH_REVIEW.md#task-handoff) on the timeline for task dates, outstanding issues and evidence. Text clients can request `review_timeline({"handoff":true})` separately.

## 0. Installation and setup

If the multi-project server and skill are enabled, follow the steps below. For a first installation from source, start with the source setup section below.

### Create or resume in multi-project mode

1. Open the project root and ask “Create a research archive for this project.” Answer any missing questions in the host UI or reply in text, for example “Name it Strawberry lesion study, create a research-archive subfolder and bind this workspace.” You can choose engineering instead. Cancelling ends the flow.
2. In an MCP Apps host you can also open the Research Archive Identity Card. The matching paths in the English example place the archive in `D:\Projects\Strawberry\research-archive`. Engineering uses `project-archive`. If the paths differ, the archive folder must be empty or new.
3. **Workspace binding** writes `.research-ledger.json` at the workspace root. Start a new chat there and ask “Resume this workspace’s archive and show the project name and UUID.” Match both before writing. For a temporary lookup, use **Current session only**. It is disabled without a reliable session ID.
4. **Already have an archive?** Choose “Bind existing archive folder”, select the folder containing `.research-lab` and specify the workspace. Stop if the UUID differs or the archive cannot be found. You can also verify identity with `lab --root "/path/to/archive" status`.

<img src="images/archive-setup-en.png" width="500" alt="Plugin setup with matching folder paths and workspace binding selected">

*Plugin running in Edge with a simulated host and sample data. Native question cards and panel display in WorkBuddy and TraeWork await device testing.*

If you already created an archive, skip to Step 2 and replace `./my-study` with the **actual archive directory**.

### Source install with a standalone archive

```bash
git clone https://github.com/W1413580489/research-ledger.git
cd research-ledger
pip install -e .
```

Run the interactive wizard **`lab setup`** once to choose your **language (`en` / `zh`)**, **optional extensions**, and **target AI client**:

```bash
lab --root ./my-study setup
```

- **`core` (default)**: Main Research Ledger only — clean, focused toolset.
- **`full`**: Core Research Ledger + optional **Field Notes** extension.
- **`notes-only`**: Standalone **Field Notes** without initializing `00~08`.

Copy the generated snippet into your client (Antigravity, Codex CLI, TRAE, WorkBuddy, DeepSeek Harness, Claude Code, or Cursor).

---

## Part 1: Core Research Ledger (5 Steps from Run to Handoff)

> Scenario: Agent A runs experiments while Agent B drafts the paper or plans the next iteration — without manual copy-pasting or accidentally citing unverified numbers.

### Step 1: Initialize Your Project

```bash
lab --root ./my-study init \
  --name "Retrieval Ablation Study" \
  --objective "Evaluate candidate pool ceiling under fixed budgets" \
  --plan "Stage 1 freeze suite -> Stage 2 run ablations -> Stage 3 adjudicate & export" \
  --profile academic-research \
  --authority git_main_authority \
  --lang en
```

> Building a personal software project? Pass `--profile personal-dev`. Prefer Chinese documents? Pass `--lang zh`.

For handoffs, read `08-current-progress.md` for research or `06-current-progress.md` for engineering, together with `TIMELINE.md`.

### Step 2: Register a plan and a run

Save this example as UTF-8 `plan.json`. Check the plan ID and replace the sample details with your own.

```json
{"plan_id":"plan-k8","title":"Candidate pool k=8 ablation","is_exploratory":true,"dataset_ref":"suite-a","protocol_ref":"proto-v1"}
```

```bash
lab --root ./my-study draft-plan --input plan.json
```

After an actual run, place its evidence and `run_manifest.json` in `evidence/runs/<batch>/` inside the archive. Follow the [manifest example](../src/research_ledger/data/templates/references/examples.md). Use `pending_verify` for agent submissions. Check the batch and evidence before recording observed results. The final command only shows the claim schema.

```bash
lab --root ./my-study reconcile
lab --root ./my-study record-claim --schema
```

### Step 3: Non-Intrusive Proposals & One-Click Human Approval

When a milestone requires freezing a dataset, changing active direction, or promoting claims to `Citable`, the agent submits a pending proposal (`lab propose`) — never silently overwriting mainline records:

```bash
lab --root ./my-study propose \
  --topic freeze-suite-a \
  --event-type activate_dataset_or_protocol \
  --title "Freeze Suite A v1 as official benchmark" \
  --scope suite-a \
  --payload-json '{"dataset_ref":"suite-a@v1","protocol_ref":"proto-v1"}'
```

The proposal pane in an agent session is read-only. A human can review, edit, approve, defer or dismiss proposals in the local terminal:

```bash
lab --root ./my-study review
```

### Step 4: Zero-Retelling Handoff to a New Agent

Switch to any new chat or AI client and say:

> *"Read `08-current-progress.md` and `TIMELINE.md`, then design the next ablation based on currently citable claims."*

The new agent immediately sees the current `ledger_seq`, active plan, isolated scoped conflicts, and exact citability boundaries without you re-explaining history.

### Step 5: Export a Verified Formal Review Pack

Package scoped, visibility-filtered documents and SHA-256 verified artifacts atomically (defaults to `public` only):

```bash
lab --root ./my-study export --out ./review-pack --mode formal --visibility public
```

---

## Part 2: Optional Extension — Field Notes (3 Steps On Demand)

> Scenario: While brainstorming across Claude, Gemini, GPT, or DeepSeek, a sharp counterargument or paper phrasing appears — you want to save **only those exact sentences** without interrupting your mainline or letting AI write a distorted summary.

### Step 1: Enable On Demand

- **Interactive Wizard**: Run `lab --root ./my-study setup` and choose `full` (or standalone `notes-only`).
- **Direct Flag**: Add `--with-notes` when generating client config (`lab setup-client codex --lang en --with-notes`).
- **Antigravity Optional Plugin**: Install [plugins/antigravity/research-ledger-field-notes](../plugins/antigravity/research-ledger-field-notes) separately.

### Step 2: Three Zero-Friction Capture Paths (Zero AI Summaries)

Every path writes to `notes/<bucket>/*.md`, pins the active `ledger_seq` & Git branch, and locks Sections 1–2 under `immutable_sha256`:

1. **Antigravity Side-Pane Panel**: Open **Field Notes**, paste the excerpt (`Ctrl+V`), and click **Save**. Bucket, source and intent are optional. Each new capture defaults to Unclassified.
2. **Paste in Any MCP Agent Chat**: Copy the useful sentences from another AI and tell your main agent:
   > *"Save these exact sentences into Counter & Risk verbatim (from DeepSeek); intent: defense against search-space critique."*
3. **One-Line Clipboard Capture (`lab note clip`)**: Copy text anywhere, then run:
   ```bash
   lab --root ./my-study note clip -b counter -s DeepSeek -m "Defense for Discussion section"
   ```

### Step 3: Card-Based Browse & Promote Mature Ideas

- **Browse & Manage Buckets** (click **Browse** in the Antigravity panel):
  - Search-only header at top; clickable **bucket cards** below with top-right `+ New`, blue **Edit** (inline on card), and red **Delete** (non-empty buckets open a confirmation dialog and safely migrate notes into `Archive`);
  - Click any bucket card to read **plain-text note cards** (Markdown `#` / `*` / `-` noise stripped automatically for readability) with bucket move dropdown and red **Archive**.
- **Promote into the Formal Ledger**: Once a note matures into a real experiment, promote it into a `04` draft plan with full traceability:
  ```bash
  lab --root ./my-study note promote <note_id> --to draft_plan --title "Multi-step drift probe"
  ```

> **Strict Isolation**: `notes/` never enters `08-current-progress.md`, `TIMELINE.md`, or `lab export --mode formal`, and is blocked (`403`) for `blind_reviewer`.

---

## Daily Command Cheat Sheet

| Goal | Command |
| :--- | :--- |
| Choose language, optional extensions & client config | `lab --root ./my-study setup` |
| Initialize a new project | `lab --root ./my-study init --name "..." --objective "..." --plan "..." --lang en` |
| Reconcile runs & refresh read-only views | `lab --root ./my-study reconcile` |
| Review & approve pending proposals | `lab --root ./my-study review` |
| Export verified formal review pack | `lab --root ./my-study export --out ./review-pack --mode formal` |
| Save clipboard snippet to Field Notes (optional) | `lab --root ./my-study note clip -b counter -s DeepSeek -m "Why it matters"` |

Further reading: [Multi-Client Setup](CLIENT_SETUP.md) · [Field Notes Reference](FIELD_NOTES.md) · [Bilingual Glossary](GLOSSARY.md)
