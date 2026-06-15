"""
Report Generator — Configuration
================================

Central configuration for the weekly tech-policy report generator.

This repo sits ALONGSIDE the two tracker repos under a common parent, e.g.:

    TPP Updates - Local/
    ├── 1. Federal Tracker Update Process/
    │   └── 3. Previous cycle outputs/<YYYY.MM.DD>/
    ├── 2. State Tracker Update Process/         (folder name configurable below)
    │   └── 3. Previous cycle outputs/<YYYY.MM.DD>/
    └── Report Generator/
        ├── 00_RUN_REPORT.py
        ├── inputs/                              (manual-drop fallback)
        └── outputs/

For each tracker and cycle date, the generator looks for two files:

  1. merged_data_with_themes_new.csv   — the NEW tech-relevant bills this cycle
  2. bill_status_changes_<DD.MM.YYYY>.csv — existing bills whose LegiScan status
                                            changed this cycle (emitted by a future
                                            edit to Script 11; optional for now)

INPUT RESOLUTION ORDER (per tracker):
  A. Sibling tracker repo:  <parent>/<tracker repo>/3. Previous cycle outputs/<date>/
  B. Local fallback:        Report Generator/inputs/<Federal|State>/<date>/

Whichever is found first wins. The local fallback lets you copy-paste files in
manually (or run the report on a machine that only has this repo), while the
sibling-repo path means zero copy-paste when all three repos are checked out
side by side.
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Repo layout
# ---------------------------------------------------------------------------

# This file lives at the repo root, so the repo root is its parent.
REPO_ROOT = Path(__file__).resolve().parent

# The common parent that (ideally) holds all three repos side by side.
PARENT_DIR = REPO_ROOT.parent

# Folder names of the two sibling tracker repos, relative to PARENT_DIR.
# Adjust these to match the actual on-disk folder names if they differ.
FEDERAL_REPO_DIRNAME = "1. Federal Tracker Update Process"
STATE_REPO_DIRNAME = "2. State Tracker Update Process"

# Inside each tracker repo, carryover files live under this subfolder.
PREVIOUS_CYCLE_SUBDIR = "3. Previous cycle outputs"

# Local manual-drop fallback inside THIS repo.
LOCAL_INPUTS_DIR = REPO_ROOT / "inputs"
LOCAL_FEDERAL_INPUTS = LOCAL_INPUTS_DIR / "Federal"
LOCAL_STATE_INPUTS = LOCAL_INPUTS_DIR / "State"

# Where reports are written.
OUTPUTS_DIR = REPO_ROOT / "outputs"

# ---------------------------------------------------------------------------
# Input file names
# ---------------------------------------------------------------------------

# New-bills file (identical name in both tracker repos).
NEW_BILLS_FILENAME = "merged_data_with_themes_new.csv"

# Status-change file prefix. Script 11 (future edit) will write
# "bill_status_changes_<DD.MM.YYYY>.csv". We match on prefix so we don't have
# to reconstruct the exact date string; whichever match is found is used.
STATUS_CHANGES_PREFIX = "bill_status_changes_"

# ---------------------------------------------------------------------------
# Column names
# ---------------------------------------------------------------------------
#
# The tracker master schema uses these columns. We read defensively: if a
# column is missing we degrade gracefully rather than crashing, because the
# federal and state schemas have drifted slightly over time. CANDIDATE_* lists
# give acceptable aliases in priority order.

CANDIDATE_BILL_NUMBER = ["bill_number", "Bill Number", "number"]
CANDIDATE_TITLE = ["title", "Title", "bill_title"]
CANDIDATE_SUMMARY = ["summary", "Summary", "paragraph_summary", "Paragraph Summary"]
CANDIDATE_STATE = ["state", "State", "jurisdiction"]
CANDIDATE_THEMES = ["themes", "Themes", "theme", "Theme", "policy_themes"]
CANDIDATE_STATUS = ["status", "Status", "bill_status"]
CANDIDATE_STATUS_DATE = ["status_date", "Status Date", "last_action_date"]
CANDIDATE_BILL_ID = ["bill_id", "Bill ID", "id"]
CANDIDATE_URL = ["url", "URL", "legiscan_url", "state_link"]

# For the status-change file specifically (old vs new columns).
CANDIDATE_OLD_STATUS = ["old_status", "Old Status", "previous_status"]
CANDIDATE_NEW_STATUS = ["new_status", "New Status", "current_status"]
CANDIDATE_OLD_STATUS_DATE = ["old_status_date", "Old Status Date"]
CANDIDATE_NEW_STATUS_DATE = ["new_status_date", "New Status Date"]

# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------

# Reuse the same model the trackers use for summaries/classification.
OPENAI_MODEL = "gpt-4o-mini"

# Caps so a huge cycle doesn't blow up the prompt. We pass at most this many
# bills' summaries into the AI generation prompt; the rest are aggregated as
# counts. Tune as needed.
MAX_BILLS_IN_PROMPT = 60

# Target lengths (guidance to the model, not hard truncation).
LINKEDIN_TARGET_WORDS = 150
EMAIL_DIGEST_TARGET_PARAGRAPHS = "3-4"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def federal_cycle_dir(date_str: str) -> Path:
    """Sibling federal repo's previous-cycle folder for a given date."""
    return PARENT_DIR / FEDERAL_REPO_DIRNAME / PREVIOUS_CYCLE_SUBDIR / date_str


def state_cycle_dir(date_str: str) -> Path:
    """Sibling state repo's previous-cycle folder for a given date."""
    return PARENT_DIR / STATE_REPO_DIRNAME / PREVIOUS_CYCLE_SUBDIR / date_str


def federal_fallback_dir(date_str: str) -> Path:
    return LOCAL_FEDERAL_INPUTS / date_str


def state_fallback_dir(date_str: str) -> Path:
    return LOCAL_STATE_INPUTS / date_str


def output_dir_for(date_str: str) -> Path:
    return OUTPUTS_DIR / date_str


def first_existing_column(df_columns, candidates) -> str | None:
    """Return the first candidate column name present in df_columns, else None."""
    cols = set(df_columns)
    for c in candidates:
        if c in cols:
            return c
    return None
