"""
Report Generator — Step 2: AI-generated copy
=============================================

Takes the combined new-bills (and optionally status-change) data and produces:

  1. A LinkedIn-length post (~150 words), combined federal + state.
  2. An email digest (3-4 paragraphs), combined federal + state.

Both are produced in a SINGLE OpenAI call returning JSON, to halve cost/latency
and keep the two pieces consistent with each other.

Degrades gracefully:
  - No OPENAI_API_KEY  -> returns clearly-labelled placeholder text so the rest
                          of the report still generates.
  - No new bills       -> returns a short "quiet week" message.

Pre-filed bills:
  Bills with LegiScan status 0 (pre-filed / not yet formally introduced) are
  excluded from the tracker, so they are filtered out here BEFORE any copy is
  written and BEFORE the federal/state counts are computed. The filter lives in
  the outputs module (filter_prefiled) so there is one source of truth.
"""

from __future__ import annotations

import json
import os

import pandas as pd
from dotenv import load_dotenv

import config

# Single source of truth for the status-0 (pre-filed) exclusion rule.
# Imported from Step 3 so the two steps can never drift apart.
try:
    from importlib import import_module
    _outputs = import_module("03_write_outputs")
    filter_prefiled = _outputs.filter_prefiled
except Exception:  # noqa: BLE001
    # Fallback: if the module can't be imported (e.g. run in isolation),
    # define an equivalent inline so filtering still happens.
    def filter_prefiled(df: "pd.DataFrame", status_col: str = "status") -> "pd.DataFrame":
        if df.empty or status_col not in df.columns:
            return df

        def _is_prefiled(val) -> bool:
            s = str(val).strip()
            if s == "" or s.lower() == "nan":
                return False
            try:
                return int(float(s)) == 0
            except ValueError:
                return False

        mask = df[status_col].apply(_is_prefiled)
        return df[~mask].reset_index(drop=True)


load_dotenv()


def _recompute_counts(new_bills: pd.DataFrame) -> tuple[int, int]:
    """Recompute (fed_count, state_count) from the (already filtered) frame.

    Needed because filtering out pre-filed bills can change the totals, and the
    counts passed in by the caller were computed before filtering. Uses the
    'source' column ("Federal" / "State"); anything not equal to "Federal"
    (case-insensitive) is treated as state.
    """
    if new_bills.empty or "source" not in new_bills.columns:
        return 0, max(len(new_bills), 0)
    src = new_bills["source"].astype(str).str.strip().str.lower()
    fed = int((src == "federal").sum())
    state = int(len(new_bills) - fed)
    return fed, state


def _build_bill_lines(new_bills: pd.DataFrame) -> tuple[str, int, int]:
    """
    Turn the new-bills frame into a compact text block for the prompt.
    Returns (text_block, n_included, n_total).
    Caps at config.MAX_BILLS_IN_PROMPT to control token cost.
    """
    n_total = len(new_bills)
    if n_total == 0:
        return "", 0, 0

    subset = new_bills.head(config.MAX_BILLS_IN_PROMPT)
    lines = []
    for _, row in subset.iterrows():
        state = str(row.get("state", "")).strip()
        num = str(row.get("bill_number", "")).strip()
        title = str(row.get("title", "")).strip()
        themes = str(row.get("themes", "")).strip()
        summary = str(row.get("summary", "")).strip()
        header = " | ".join(p for p in [state, num, themes] if p and p != "nan")
        body = summary or title
        lines.append(f"- {header}: {body}")
    return "\n".join(lines), len(subset), n_total


def _theme_counts(new_bills: pd.DataFrame) -> str:
    """Aggregate theme frequency to give the model a sense of the big picture."""
    if new_bills.empty or "themes" not in new_bills.columns:
        return ""
    counts: dict[str, int] = {}
    for raw in new_bills["themes"].fillna(""):
        for theme in str(raw).replace(";", ",").split(","):
            t = theme.strip()
            if t and t.lower() != "nan":
                counts[t] = counts.get(t, 0) + 1
    if not counts:
        return ""
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    return ", ".join(f"{theme} ({n})" for theme, n in ranked[:12])


SYSTEM_PROMPT = (
    "You are a policy communications writer for a technology-policy think tank. "
    "You write clear, accurate, non-hyperbolic summaries of legislative activity "
    "for a professional but non-technical audience. You never invent bills, "
    "numbers, or facts beyond what you are given. You do not use emoji."
)


def _build_user_prompt(
    date_str: str,
    fed_count: int,
    state_count: int,
    bill_block: str,
    n_included: int,
    n_total: int,
    theme_summary: str,
    status_count: int,
) -> str:
    overflow_note = ""
    if n_included < n_total:
        overflow_note = (
            f"\n(Note: {n_total} new bills total this cycle; only the first "
            f"{n_included} are listed above. Reflect the full count in framing.)"
        )

    status_note = (
        f"\nSeparately, {status_count} existing bills changed legislative status "
        "this cycle. You may reference this in the email digest as a sign of "
        "legislative momentum, but do not fabricate specifics."
        if status_count
        else ""
    )

    return f"""Cycle date: {date_str}

This week the technology-policy tracker added {fed_count} new federal bills and \
{state_count} new US state bills ({fed_count + state_count} total) relevant to \
technology policy.

Dominant themes (with counts): {theme_summary or "n/a"}

New bills this cycle:
{bill_block or "(none)"}{overflow_note}{status_note}

Write TWO pieces of copy. Return ONLY a JSON object, no markdown, no backticks, \
with exactly these keys:

"linkedin_post": A LinkedIn post of about {config.LINKEDIN_TARGET_WORDS} words. \
Lead with the headline number, highlight 2-3 of the most notable themes or \
bills, and close with a light call to engage. Professional, plain language, no \
emoji, no hashtags-as-spam (at most 2-3 relevant hashtags at the very end).

"email_digest": An email digest of {config.EMAIL_DIGEST_TARGET_PARAGRAPHS} \
short paragraphs suitable for forwarding to non-technical colleagues. Open with \
the totals, then walk through the most salient federal and state developments \
(grouped sensibly), then a brief forward-looking close. No bullet lists, no \
emoji. Write in flowing prose."""


def _placeholder(reason: str, fed_count: int, state_count: int, date_str: str) -> dict:
    total = fed_count + state_count
    li = (
        f"[AI copy not generated — {reason}]\n\n"
        f"This cycle ({date_str}) added {total} new technology-policy bills "
        f"({fed_count} federal, {state_count} state). "
        "Generate copy by setting OPENAI_API_KEY and re-running."
    )
    em = (
        f"[AI copy not generated — {reason}]\n\n"
        f"Summary of cycle {date_str}: {total} new bills "
        f"({fed_count} federal, {state_count} state). "
        "The full bill list is in the attached spreadsheet."
    )
    return {"linkedin_post": li, "email_digest": em}


def generate_copy(
    date_str: str,
    new_bills: pd.DataFrame,
    fed_count: int,
    state_count: int,
    status_count: int,
) -> dict:
    """Returns {"linkedin_post": str, "email_digest": str}."""
    # Drop pre-filed (status 0) bills first, then recompute the counts so the
    # prompt (and placeholder copy) reflect only tracker-eligible bills.
    new_bills = filter_prefiled(new_bills)
    fed_count, state_count = _recompute_counts(new_bills)

    if fed_count + state_count == 0:
        msg = (
            f"No new technology-policy bills were identified this cycle ({date_str}). "
            "A quiet week for tech legislation."
        )
        return {"linkedin_post": msg, "email_digest": msg}

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return _placeholder("OPENAI_API_KEY not set", fed_count, state_count, date_str)

    bill_block, n_included, n_total = _build_bill_lines(new_bills)
    theme_summary = _theme_counts(new_bills)
    user_prompt = _build_user_prompt(
        date_str, fed_count, state_count, bill_block,
        n_included, n_total, theme_summary, status_count,
    )

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.4,
        )
        content = resp.choices[0].message.content or "{}"
        data = json.loads(content)
        return {
            "linkedin_post": data.get("linkedin_post", "").strip()
            or "[LinkedIn post missing from model response]",
            "email_digest": data.get("email_digest", "").strip()
            or "[Email digest missing from model response]",
        }
    except Exception as e:  # noqa: BLE001
        return _placeholder(f"OpenAI call failed: {e}", fed_count, state_count, date_str)