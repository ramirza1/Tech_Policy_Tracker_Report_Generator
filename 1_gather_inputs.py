"""
Report Generator — Step 1: Gather inputs
========================================

Locates and loads the two input files per tracker (federal + state):

  - merged_data_with_themes_new.csv      (new bills this cycle)
  - bill_status_changes_<date>.csv       (status changes this cycle; optional)

Resolution order per tracker: sibling repo first, then local fallback.
Returns a normalised structure the downstream steps can rely on, regardless
of which schema variant the source file used.

This module is import-safe (no side effects on import) and can also be run
directly for a quick diagnostic of what it can/can't find for a given date.
"""

from __future__ import annotations

import sys
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

import config


@dataclass
class TrackerInputs:
    """Loaded, normalised inputs for one tracker (federal or state)."""

    source: str  # "Federal" or "State"
    new_bills: pd.DataFrame = field(default_factory=pd.DataFrame)
    status_changes: pd.DataFrame = field(default_factory=pd.DataFrame)
    new_bills_path: Path | None = None
    status_changes_path: Path | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def new_bill_count(self) -> int:
        return len(self.new_bills)

    @property
    def status_change_count(self) -> int:
        return len(self.status_changes)


def _resolve_dir(primary: Path, fallback: Path, source: str, notes: list[str]) -> Path | None:
    """Pick the first directory that exists; record which one in notes."""
    if primary.is_dir():
        notes.append(f"[{source}] Using sibling-repo inputs: {primary}")
        return primary
    if fallback.is_dir():
        notes.append(f"[{source}] Sibling repo not found; using local fallback: {fallback}")
        return fallback
    notes.append(
        f"[{source}] No input folder found. Looked in:\n"
        f"           sibling: {primary}\n"
        f"           fallback: {fallback}"
    )
    return None


def _find_status_file(directory: Path) -> Path | None:
    """Find the bill_status_changes_*.csv in a directory, if present."""
    matches = sorted(directory.glob(f"{config.STATUS_CHANGES_PREFIX}*.csv"), reverse=True)
    return matches[0] if matches else None


def _normalise_new_bills(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """
    Map the source schema onto a canonical set of columns:
      source, bill_number, state, title, summary, themes, status, status_date, url
    Missing columns become empty strings. 'source' is stamped in.
    """
    cols = df.columns
    mapping = {
        "bill_number": config.first_existing_column(cols, config.CANDIDATE_BILL_NUMBER),
        "state": config.first_existing_column(cols, config.CANDIDATE_STATE),
        "title": config.first_existing_column(cols, config.CANDIDATE_TITLE),
        "summary": config.first_existing_column(cols, config.CANDIDATE_SUMMARY),
        "themes": config.first_existing_column(cols, config.CANDIDATE_THEMES),
        "status": config.first_existing_column(cols, config.CANDIDATE_STATUS),
        "status_date": config.first_existing_column(cols, config.CANDIDATE_STATUS_DATE),
        "url": config.first_existing_column(cols, config.CANDIDATE_URL),
    }

    out = pd.DataFrame()
    out["source"] = [source] * len(df)
    for canonical, src_col in mapping.items():
        out[canonical] = df[src_col].astype(str).fillna("") if src_col else ""
    # Federal rows often have no 'state' value; stamp "US (Federal)" for clarity.
    if source == "Federal":
        out["state"] = out["state"].replace({"": "US (Federal)", "nan": "US (Federal)"})
    return out


def _normalise_status_changes(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Canonical columns for the status-change file."""
    cols = df.columns
    mapping = {
        "bill_number": config.first_existing_column(cols, config.CANDIDATE_BILL_NUMBER),
        "state": config.first_existing_column(cols, config.CANDIDATE_STATE),
        "title": config.first_existing_column(cols, config.CANDIDATE_TITLE),
        "summary": config.first_existing_column(cols, config.CANDIDATE_SUMMARY),
        "old_status": config.first_existing_column(cols, config.CANDIDATE_OLD_STATUS),
        "new_status": config.first_existing_column(cols, config.CANDIDATE_NEW_STATUS),
        "old_status_date": config.first_existing_column(cols, config.CANDIDATE_OLD_STATUS_DATE),
        "new_status_date": config.first_existing_column(cols, config.CANDIDATE_NEW_STATUS_DATE),
        "url": config.first_existing_column(cols, config.CANDIDATE_URL),
    }
    out = pd.DataFrame()
    out["source"] = [source] * len(df)
    for canonical, src_col in mapping.items():
        out[canonical] = df[src_col].astype(str).fillna("") if src_col else ""
    if source == "Federal":
        out["state"] = out["state"].replace({"": "US (Federal)", "nan": "US (Federal)"})
    return out


def _read_csv_safe(path: Path, notes: list[str], source: str) -> pd.DataFrame | None:
    try:
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    except Exception as e:  # noqa: BLE001 — we want to degrade, not crash
        notes.append(f"[{source}] Failed to read {path.name}: {e}")
        return None


def _copy_to_fallback_if_needed(
    src_path: Path,
    fallback_dir: Path,
    chosen_dir: Path,
    notes: list[str],
    source: str,
) -> Path | None:
    """
    If the file was sourced from the sibling repo, copy it into the local
    dated fallback folder so this report cycle has a local record of inputs.

    If the chosen directory is already the fallback directory, do nothing.
    """
    try:
        if chosen_dir.resolve() == fallback_dir.resolve():
            return None

        fallback_dir.mkdir(parents=True, exist_ok=True)
        dest_path = fallback_dir / src_path.name

        shutil.copy2(src_path, dest_path)

        notes.append(
            f"[{source}] Copied input to local fallback archive: {dest_path}"
        )

        return dest_path

    except Exception as e:  # noqa: BLE001
        notes.append(
            f"[{source}] Failed to copy {src_path.name} to local fallback archive: {e}"
        )
        return None

def gather_one(source: str, primary_dir: Path, fallback_dir: Path) -> TrackerInputs:
    inputs = TrackerInputs(source=source)
    chosen = _resolve_dir(primary_dir, fallback_dir, source, inputs.notes)
    if chosen is None:
        return inputs

    # New bills
    new_path = chosen / config.NEW_BILLS_FILENAME
    if new_path.is_file():
        copied_path = _copy_to_fallback_if_needed(
            new_path,
            fallback_dir,
            chosen,
            inputs.notes,
            source,
        )

        df = _read_csv_safe(new_path, inputs.notes, source)
        if df is not None:
            inputs.new_bills = _normalise_new_bills(df, source)
            inputs.new_bills_path = copied_path or new_path
            inputs.notes.append(f"[{source}] Loaded {len(df)} new bills from {new_path.name}")
    else:
        inputs.notes.append(f"[{source}] {config.NEW_BILLS_FILENAME} not found in {chosen}")

    # Status changes optional
    status_path = _find_status_file(chosen)
    if status_path is not None:
        copied_path = _copy_to_fallback_if_needed(
            status_path,
            fallback_dir,
            chosen,
            inputs.notes,
            source,
        )

        df = _read_csv_safe(status_path, inputs.notes, source)
        if df is not None:
            inputs.status_changes = _normalise_status_changes(df, source)
            inputs.status_changes_path = copied_path or status_path
            inputs.notes.append(
                f"[{source}] Loaded {len(df)} status changes from {status_path.name}"
            )
    else:
        inputs.notes.append(
            f"[{source}] No status-change file yet "
            f"(expected {config.STATUS_CHANGES_PREFIX}*.csv) — section will be empty."
        )

    return inputs


def gather_all(date_str: str) -> tuple[TrackerInputs, TrackerInputs]:
    federal = gather_one(
        "Federal",
        config.federal_cycle_dir(date_str),
        config.federal_fallback_dir(date_str),
    )
    state = gather_one(
        "State",
        config.state_cycle_dir(date_str),
        config.state_fallback_dir(date_str),
    )
    return federal, state


def combined_new_bills(federal: TrackerInputs, state: TrackerInputs) -> pd.DataFrame:
    frames = [f.new_bills for f in (federal, state) if not f.new_bills.empty]
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def combined_status_changes(federal: TrackerInputs, state: TrackerInputs) -> pd.DataFrame:
    frames = [f.status_changes for f in (federal, state) if not f.status_changes.empty]
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


if __name__ == "__main__":
    # Quick diagnostic: python 1_gather_inputs.py 2026.06.15
    if len(sys.argv) < 2:
        print("Usage: python 1_gather_inputs.py <YYYY.MM.DD>")
        sys.exit(1)
    date_str = sys.argv[1]
    fed, st = gather_all(date_str)
    for inp in (fed, st):
        print(f"\n=== {inp.source} ===")
        for note in inp.notes:
            print("  " + note)
        print(f"  -> new bills: {inp.new_bill_count}, status changes: {inp.status_change_count}")
