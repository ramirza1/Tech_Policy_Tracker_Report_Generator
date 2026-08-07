"""
Report Generator — Step 3: Write outputs
=========================================

Produces two deliverables in outputs/<date>/:

  1. Weekly_Tech_Policy_Report_<date>.docx
        - Header + cycle date
        - At-a-glance counts (federal / state / total, status changes)
        - LinkedIn post (ready to copy-paste)
        - Email digest (ready to copy-paste)
        - New bills table (combined federal + state)
        - Status changes table (if available)

  2. New_Bills_<date>.xlsx
        - One row per new bill, combined federal + state, with summaries.
        - A separate "Status Changes" sheet if that data exists.

Uses python-docx and openpyxl (both pip-installable, cross-platform). These run
on your Windows machine; no LibreOffice or Node required.

Design choices follow Anthropic's docx/xlsx authoring guidance:
  - Explicit page size (US Letter), Arial default font.
  - Tables given explicit widths; light borders; no unicode-bullet hacks.
  - Excel: professional font, frozen header row, sensible column widths.

Pre-filed bills:
  Bills with LegiScan status 0 (pre-filed / not yet formally introduced) are
  excluded from the tracker, so they are also filtered out of the report here
  via filter_prefiled(). This is the single source of truth for that rule;
  Step 2 (copy generation) imports the same helper.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

import config

# docx
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

# xlsx
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


# ===========================================================================
# LegiScan status code lookup
# ===========================================================================
# Per LegiScan API user manual — "status" / "progress" event codes.
LEGISCAN_STATUS_MAP = {
    "0": "N/A (Pre-filed)",
    "1": "Introduced",
    "2": "Engrossed",
    "3": "Enrolled",
    "4": "Passed",
    "5": "Vetoed",
    "6": "Failed",
    "7": "Override",
    "8": "Chaptered",
    "9": "Refer",
    "10": "Report Pass",
    "11": "Report DNP",
    "12": "Draft",
}


def _humanize_status(val) -> str:
    """Map a LegiScan status/progress code to its human-readable label.
    Falls back to the raw value if it isn't a recognized code (so unexpected
    or blank values still render instead of disappearing silently).
    """
    s = str(val).strip()
    if s == "" or s.lower() == "nan":
        return ""
    try:
        key = str(int(float(s)))  # handles "1", "1.0", 1, 1.0
    except ValueError:
        key = s
    return LEGISCAN_STATUS_MAP.get(key, s)


def _humanize_status_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df with old_status/new_status converted to labels."""
    if df.empty:
        return df
    df = df.copy()
    for col in ("old_status", "new_status"):
        if col in df.columns:
            df[col] = df[col].apply(_humanize_status)
    return df


# ===========================================================================
# Pre-filed (status 0) filtering — shared source of truth
# ===========================================================================

def _is_prefiled(val) -> bool:
    """True if a raw LegiScan status value represents code 0 (pre-filed).
    Tolerates "0", "0.0", 0, 0.0. Blank/non-numeric values are NOT pre-filed.
    """
    s = str(val).strip()
    if s == "" or s.lower() == "nan":
        return False
    try:
        return int(float(s)) == 0
    except ValueError:
        return False


def filter_prefiled(df: pd.DataFrame, status_col: str = "status") -> pd.DataFrame:
    """Drop pre-filed bills (LegiScan status 0).

    These are not yet formally introduced and are excluded from the tracker,
    so they should not appear in the report. If the status column is absent,
    the frame is returned unchanged (nothing to filter on).
    """
    if df.empty or status_col not in df.columns:
        return df
    mask = df[status_col].apply(_is_prefiled)
    return df[~mask].reset_index(drop=True)


# ===========================================================================
# Word report
# ===========================================================================

HEADER_BLUE = RGBColor(0x2E, 0x75, 0xB6)
GREY = RGBColor(0x55, 0x55, 0x55)


def _set_base_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Arial"
    normal.font.size = Pt(11)


def _add_title(doc: Document, date_str: str) -> None:
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = t.add_run("Technology Policy Tracker — Weekly Update")
    run.bold = True
    run.font.size = Pt(20)
    run.font.color.rgb = HEADER_BLUE
    run.font.name = "Arial"

    sub = doc.add_paragraph()
    s = sub.add_run(f"Cycle date: {date_str}")
    s.font.size = Pt(11)
    s.font.color.rgb = GREY
    s.italic = True


def _add_heading(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    run.bold = True
    run.font.size = Pt(14)
    run.font.color.rgb = HEADER_BLUE
    run.font.name = "Arial"


def _add_counts(doc: Document, fed: int, state: int, status: int) -> None:
    _add_heading(doc, "At a glance")
    table = doc.add_table(rows=2, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.style = "Light Grid Accent 1"
    headers = ["New federal bills", "New state bills", "New bills (total)", "Status changes"]
    values = [str(fed), str(state), str(fed + state), str(status)]
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        run.bold = True
        run.font.size = Pt(10)
    for i, v in enumerate(values):
        cell = table.rows[1].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(v)
        run.font.size = Pt(16)
        run.bold = True


def _add_copy_block(doc: Document, heading: str, body: str, mono_note: str) -> None:
    _add_heading(doc, heading)
    note = doc.add_paragraph()
    n = note.add_run(mono_note)
    n.italic = True
    n.font.size = Pt(9)
    n.font.color.rgb = GREY
    # Body may contain blank-line-separated paragraphs.
    for para in body.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        doc.add_paragraph(para)


def _add_bills_table(doc: Document, df: pd.DataFrame) -> None:
    _add_heading(doc, "New bills this cycle")
    if df.empty:
        doc.add_paragraph("No new bills this cycle.")
        return

    cols = ["source", "state", "bill_number", "themes", "summary"]
    labels = ["Source", "State", "Bill", "Themes", "Summary"]
    cols = [c for c in cols if c in df.columns]
    labels = labels[: len(cols)]

    table = doc.add_table(rows=1, cols=len(cols))
    table.style = "Light Grid Accent 1"
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, lab in enumerate(labels):
        cell = table.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(lab)
        run.bold = True
        run.font.size = Pt(9)

    for _, row in df.iterrows():
        cells = table.add_row().cells
        for i, c in enumerate(cols):
            val = str(row.get(c, "")).strip()
            if val.lower() == "nan":
                val = ""
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(val)
            run.font.size = Pt(9)

    # Column widths (US Letter content width ~6.5"): summary widest.
    widths = {
        "source": Inches(0.7),
        "state": Inches(0.9),
        "bill_number": Inches(0.9),
        "themes": Inches(1.3),
        "summary": Inches(2.7),
    }
    for i, c in enumerate(cols):
        for row in table.rows:
            row.cells[i].width = widths.get(c, Inches(1.0))


def _add_status_table(doc: Document, df: pd.DataFrame) -> None:
    _add_heading(doc, "Status changes this cycle")
    if df.empty:
        doc.add_paragraph(
            "No status-change data available for this cycle. "
            "(This section populates once Script 11 emits a "
            "bill_status_changes file.)"
        )
        return

    df = _humanize_status_columns(df)

    cols = ["source", "state", "bill_number", "old_status", "new_status", "new_status_date"]
    labels = ["Source", "State", "Bill", "Was", "Now", "Date"]
    cols = [c for c in cols if c in df.columns]
    labels = labels[: len(cols)]

    table = doc.add_table(rows=1, cols=len(cols))
    table.style = "Light Grid Accent 1"
    for i, lab in enumerate(labels):
        cell = table.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(lab)
        run.bold = True
        run.font.size = Pt(9)
    for _, row in df.iterrows():
        cells = table.add_row().cells
        for i, c in enumerate(cols):
            val = str(row.get(c, "")).strip()
            if val.lower() == "nan":
                val = ""
            cells[i].text = ""
            run = cells[i].paragraphs[0].add_run(val)
            run.font.size = Pt(9)


def write_word_report(
    date_str: str,
    out_dir: Path,
    combined_new: pd.DataFrame,
    combined_status: pd.DataFrame,
    fed_count: int,
    state_count: int,
    copy: dict,
) -> Path:
    # Drop pre-filed (status 0) bills before anything is rendered.
    combined_new = filter_prefiled(combined_new)

    doc = Document()
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    for m in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
        setattr(section, m, Inches(1))

    _set_base_styles(doc)
    _add_title(doc, date_str)
    _add_counts(doc, fed_count, state_count, len(combined_status))

    _add_copy_block(
        doc,
        "LinkedIn post",
        copy.get("linkedin_post", ""),
        "Ready to copy-paste. Review before posting.",
    )
    _add_copy_block(
        doc,
        "Email digest",
        copy.get("email_digest", ""),
        "Ready to copy-paste into an email to colleagues.",
    )

    _add_bills_table(doc, combined_new)
    _add_status_table(doc, combined_status)

    out_path = out_dir / f"Weekly_Tech_Policy_Report_{date_str}.docx"
    doc.save(str(out_path))
    return out_path


# ===========================================================================
# Excel workbook
# ===========================================================================

THIN = Side(style="thin", color="CCCCCC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", start_color="2E75B6")
HEADER_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=11)
BODY_FONT = Font(name="Arial", size=10)


def _write_sheet(ws, df: pd.DataFrame, columns: list[str], labels: list[str]) -> None:
    cols = [c for c in columns if c in df.columns]
    labels = labels[: len(cols)]
    ws.append(labels)
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = BORDER
    for _, row in df.iterrows():
        vals = []
        for c in cols:
            v = str(row.get(c, "")).strip()
            vals.append("" if v.lower() == "nan" else v)
        ws.append(vals)
    for r in ws.iter_rows(min_row=2):
        for cell in r:
            cell.font = BODY_FONT
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = BORDER
    # Column widths
    width_map = {
        "source": 12, "state": 16, "bill_number": 14, "themes": 26,
        "title": 40, "summary": 60, "old_status": 22, "new_status": 22,
        "old_status_date": 16, "new_status_date": 16, "url": 30,
    }
    for i, c in enumerate(cols, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width_map.get(c, 18)
    ws.freeze_panes = "A2"


def write_excel(
    date_str: str,
    out_dir: Path,
    combined_new: pd.DataFrame,
    combined_status: pd.DataFrame,
) -> Path:
    # Drop pre-filed (status 0) bills before writing the workbook.
    combined_new = filter_prefiled(combined_new)

    wb = Workbook()
    ws = wb.active
    ws.title = "New Bills"
    _write_sheet(
        ws,
        combined_new if not combined_new.empty else pd.DataFrame(
            columns=["source", "state", "bill_number", "themes", "title", "summary", "url"]
        ),
        ["source", "state", "bill_number", "themes", "title", "summary", "url"],
        ["Source", "State", "Bill", "Themes", "Title", "Summary", "URL"],
    )

    if not combined_status.empty:
        ws2 = wb.create_sheet("Status Changes")
        _write_sheet(
            ws2,
            _humanize_status_columns(combined_status),
            ["source", "state", "bill_number", "title", "old_status",
             "new_status", "old_status_date", "new_status_date", "url"],
            ["Source", "State", "Bill", "Title", "Was", "Now",
             "Old Date", "New Date", "URL"],
        )

    out_path = out_dir / f"New_Bills_{date_str}.xlsx"
    wb.save(str(out_path))
    return out_path