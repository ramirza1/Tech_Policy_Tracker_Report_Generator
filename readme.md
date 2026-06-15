# Technology Policy Tracker — Weekly Report Generator

This repo produces a **combined federal + state weekly report** for sharing with
non-technical colleagues. It reads the outputs of the two tracker pipelines
(federal and state), and generates:

- A **Word report** (`.docx`) — at-a-glance counts, a ready-to-paste LinkedIn
  post, a ready-to-paste email digest, a table of new bills, and a table of
  status changes.
- An **Excel workbook** (`.xlsx`) — every new bill this cycle (federal + state),
  with summaries, plus a status-changes sheet when that data exists.

It does **not** send email. You share the two files (and, if you like, the raw
`merged_data_with_themes_new.csv` files) yourself, and paste the AI copy blocks
from the Word report into LinkedIn / your email client.

It only **reads** from the tracker repos — it never modifies them.

## TL;DR

```bash
python 00_RUN_REPORT.py                 # today's date
python 00_RUN_REPORT.py 2026.06.15      # a specific cycle date
```

Outputs land in `outputs/<YYYY.MM.DD>/`.

## How it finds inputs

For each tracker and a given cycle date, it needs up to two files:

| File | What it is | Required? |
|------|-----------|-----------|
| `merged_data_with_themes_new.csv` | New tech-relevant bills added this cycle | Yes |
| `bill_status_changes_<DD.MM.YYYY>.csv` | Existing bills whose status changed | Optional (see Phase 2) |

It looks in two places, **in this order**:

1. **Sibling tracker repo** (zero copy-paste), if the three repos sit side by
   side under one parent folder:

   ```
   TPP Updates - Local/
   ├── 1. Federal Tracker Update Process/
   │   └── 3. Previous cycle outputs/<date>/
   ├── 2. State Tracker Update Process/
   │   └── 3. Previous cycle outputs/<date>/
   └── Report Generator/        ← this repo
   ```

2. **Local fallback** — `inputs/Federal/<date>/` and `inputs/State/<date>/` in
   this repo, where you can manually drop the files.

Whichever it finds first wins. If neither has data for that date, the report
still generates (empty), and the console tells you what it looked for and where.

> If your tracker repo folders are named differently, edit
> `FEDERAL_REPO_DIRNAME` / `STATE_REPO_DIRNAME` in `config.py`.

## Setup

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt

copy env.example .env      # Windows  (cp on macOS/Linux)
# then put your OpenAI key in .env
```

Only `OPENAI_API_KEY` is needed. If it's missing, the report still generates
with clearly-labelled placeholder copy instead of the AI text — so you can test
the plumbing without spending anything.

## What each file does

| File | Role |
|------|------|
| `00_RUN_REPORT.py` | Orchestrator: gather → AI copy → write outputs |
| `config.py` | Paths, repo folder names, column aliases, model settings |
| `1_gather_inputs.py` | Locates and loads the input files; normalises schema |
| `2_generate_ai_summaries.py` | LinkedIn post + email digest via OpenAI (one call) |
| `3_write_report.py` | Builds the `.docx` and `.xlsx` |

Each numbered script can also be run/inspected on its own. For example, to see
what the gatherer can find for a date without generating anything:

```bash
python 1_gather_inputs.py 2026.06.15
```

## Cost

One OpenAI call per run (`gpt-4o-mini`), regardless of bill count — both copy
pieces come back in a single JSON response. Effectively a rounding error
compared with a tracker cycle.

---

## Phase 2 — still to wire up

This repo is built to consume two files per tracker, but **the status-change
file does not exist yet**. Until it does, the "status changes" section of the
report is empty (and says so). Two changes are needed in *each* tracker repo:

1. **Script 11 (`Update bill status`)** — before overwriting statuses, capture
   each bill's old `(status, status_date)`; after the update, diff against the
   new values and write out only the rows where the **LegiScan status code**
   genuinely changed (ignore session-flag/schema-only changes) to
   `bill_status_changes_<DD.MM.YYYY>.csv`.

2. **The orchestrator (`00_RUN_ALL_SCRIPTS.py`)** — route both
   `merged_data_with_themes_new.csv` **and** the new
   `bill_status_changes_<date>.csv` into `3. Previous cycle outputs/<date>/`
   during cleanup (they are currently treated as intermediates and end up in
   `1. Backup files.../Intermediate Outputs/`).

Once those land, this repo picks the status file up automatically — no change
needed here.

## What goes in git

Track: all `.py`, `readme.md`, `requirements.txt`, `env.example`, `.gitignore`,
and the empty `inputs/.../.gitkeep` files.

Don't track: `.env`, `outputs/`, and anything you drop into `inputs/Federal/` or
`inputs/State/` (bill data; excluded by default).
