"""
Report Generator — Orchestrator
===============================

Generates the weekly combined (federal + state) technology-policy report.

Run from the repo root:
    python 00_RUN_REPORT.py                 # uses today's date (YYYY.MM.DD)
    python 00_RUN_REPORT.py 2026.06.15      # explicit cycle date

What it does:
  1. Locates the two input files per tracker (new bills + status changes),
     reading from the sibling tracker repos if present, else local inputs/.
  2. Generates a LinkedIn post and an email digest via OpenAI (single call).
  3. Writes a Word report and an Excel workbook into outputs/<date>/.

Nothing here is destructive and nothing touches the tracker repos — it only
reads from them. Safe to re-run.

Module filenames start with digits, so we import them via importlib.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import config


def _load_module(filename: str, alias: str):
    path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return module


gather = _load_module("1_gather_inputs.py", "gather_inputs")
ai = _load_module("2_generate_ai_summaries.py", "generate_ai_summaries")
writer = _load_module("3_write_report.py", "write_report")


def _banner(text: str) -> None:
    print("\n" + "=" * 70)
    print(text)
    print("=" * 70)


def main() -> None:
    date_str = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime("%Y.%m.%d")

    # Validate date format early.
    try:
        datetime.strptime(date_str, "%Y.%m.%d")
    except ValueError:
        print(f"ERROR: '{date_str}' is not a valid YYYY.MM.DD date.")
        sys.exit(1)

    _banner(f"WEEKLY TECH-POLICY REPORT — cycle {date_str}")

    # ---- Step 1: gather ----
    _banner("Step 1: Gathering inputs")
    federal, state = gather.gather_all(date_str)
    for inp in (federal, state):
        print(f"\n[{inp.source}]")
        for note in inp.notes:
            print("  " + note)

    combined_new = gather.combined_new_bills(federal, state)
    combined_status = gather.combined_status_changes(federal, state)
    fed_count = federal.new_bill_count
    state_count = state.new_bill_count

    print(
        f"\n  Combined: {fed_count} federal + {state_count} state "
        f"= {fed_count + state_count} new bills; "
        f"{len(combined_status)} status changes."
    )

    if fed_count + state_count == 0 and combined_status.empty:
        print(
            "\n  ⚠ No input data found for this date. Check the date and that the "
            "tracker cycles have completed. Report will still generate (empty)."
        )

    # ---- Step 2: AI copy ----
    _banner("Step 2: Generating AI copy")
    copy = ai.generate_copy(
        date_str, combined_new, fed_count, state_count, len(combined_status)
    )
    print("  LinkedIn post and email digest generated.")
    if copy.get("linkedin_post", "").startswith("[AI copy not generated"):
        print("  ⚠ Placeholder copy used — see message in the report.")

    # ---- Step 3: write outputs ----
    _banner("Step 3: Writing outputs")
    out_dir = config.output_dir_for(date_str)
    out_dir.mkdir(parents=True, exist_ok=True)

    docx_path = writer.write_word_report(
        date_str, out_dir, combined_new, combined_status,
        fed_count, state_count, copy,
    )
    print(f"  Word report:  {docx_path}")

    xlsx_path = writer.write_excel(date_str, out_dir, combined_new, combined_status)
    print(f"  Excel file:   {xlsx_path}")

    _banner("DONE")
    print(f"  Outputs in: {out_dir}")
    print("  Share the .docx (readable report) + .xlsx (full bill list) with colleagues.")
    print("  The two AI copy blocks are inside the .docx, ready to copy-paste.")


if __name__ == "__main__":
    main()
