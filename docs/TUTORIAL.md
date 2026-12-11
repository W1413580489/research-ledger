# Research Ledger — 5-Minute Tutorial

> A practical, scenario-driven walkthrough covering a real day of multi-agent work: **Part 1: Core Research Ledger** and **Part 2: Optional Field Notes Extension**.

---

## 0. Install & Interactive Setup (1 min)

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

This generates the `00~08` document skeleton and `TIMELINE.md`. **For daily handoffs, every agent only needs to read one entry page: `08-current-progress.md`.**

### Step 2: Record Draft Plans & Experiment Batches (Zero Extra LLM Calls)

```bash
# Draft an experiment plan in 04 (freely editable, no approval needed)
lab --root ./my-study draft-plan --plan-id plan-k8 --title "Candidate pool k=8 ablation"

# Record an objective batch and a metric claim (defaults to `unapproved`)
lab --root ./my-study record-batch --batch-id batch-01 --plan-id plan-k8 --status finished --verify verified
lab --root ./my-study record-claim \
  --pool suite-a --comparison "k=8 vs k=4" --metric recall \
  --value "84.0%" --batch-id batch-01 --evidence-id ev-run01
```

If your runs write `evidence/runs/**/run_manifest.json`, finish each session with a single deterministic reconcile command:

```bash
lab --root ./my-study reconcile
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

Review and approve/edit/defer/dismiss whenever convenient using the terminal panel (or the Antigravity **Proposal Review** side pane):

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

1. **Antigravity Side-Pane Panel**: Open **Field Notes**, paste the excerpt (`Ctrl+V`), pick a bucket (`Support Evidence` / `Counter & Risk` / `Paper Material` / `Conditional Reserve`) and source AI, optionally jot down why it matters, and click **Save** (form resets cleanly after every save).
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
