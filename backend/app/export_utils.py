from __future__ import annotations

from typing import Any, Dict, List
from openpyxl import Workbook
from openpyxl.utils import get_column_letter


def _autosize_columns(ws, max_width: int = 60) -> None:
    """Auto fit columns (simple heuristic)"""
    for col in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col)
        best = 10
        for row in range(1, min(ws.max_row, 200) + 1):
            v = ws.cell(row=row, column=col).value
            if v is None:
                continue
            best = max(best, min(len(str(v)) + 2, max_width))
        ws.column_dimensions[col_letter].width = best


def backlog_to_workbook(backlog: Dict[str, Any]) -> Workbook:
    """
    Convert backlog JSON (your existing structure) to an Excel workbook.

    Expected backlog format:
    {
      "epics": [...],
      "user_stories": [
        {
          "story_id": "...",
          "epic": "...",
          "user_story": "...",
          "description": "...",
          "acceptance_criteria": [{"given": "...", "when": "...", "then": "..."}],
          "priority": "Must|Should|Could",
          "linked_requirements": ["R1","R2"]
        }
      ],
      "open_questions": [...]
    }
    """
    wb = Workbook()

    # -------------------------
    # Sheet 1: Epics
    # -------------------------
    ws_epics = wb.active
    ws_epics.title = "Epics"
    ws_epics.append(["Epic"])

    for e in (backlog.get("epics") or []):
        s = str(e or "").strip()
        if s:
            ws_epics.append([s])

    _autosize_columns(ws_epics)

    # -------------------------
    # Sheet 2: User Stories
    # -------------------------
    ws_us = wb.create_sheet("User Stories")
    ws_us.append([
        "Story ID",
        "Epic",
        "User Story",
        "Description",
        "Priority",
        "Linked Requirements",
        "Acceptance Criteria (Given/When/Then)",
    ])

    stories = backlog.get("user_stories") or []
    if not isinstance(stories, list):
        stories = []

    for s in stories:
        if not isinstance(s, dict):
            continue

        linked = s.get("linked_requirements") or []
        if isinstance(linked, list):
            linked_str = ", ".join([str(x).strip() for x in linked if str(x).strip()])
        else:
            linked_str = ""

        ac_list = s.get("acceptance_criteria") or []
        ac_lines: List[str] = []
        if isinstance(ac_list, list):
            for i, ac in enumerate(ac_list, start=1):
                if isinstance(ac, dict):
                    given = str(ac.get("given") or "").strip()
                    when = str(ac.get("when") or "").strip()
                    then = str(ac.get("then") or "").strip()
                    if given or when or then:
                        ac_lines.append(f"{i}) GIVEN: {given} | WHEN: {when} | THEN: {then}")
                else:
                    txt = str(ac or "").strip()
                    if txt:
                        ac_lines.append(f"{i}) {txt}")

        ac_text = "\n".join(ac_lines)

        ws_us.append([
            str(s.get("story_id") or "").strip(),
            str(s.get("epic") or "").strip(),
            str(s.get("user_story") or "").strip(),
            str(s.get("description") or "").strip(),
            str(s.get("priority") or "Should").strip(),
            linked_str,
            ac_text,
        ])

    # wrap AC cell for readability
    for row in ws_us.iter_rows(min_row=2, min_col=7, max_col=7):
        for cell in row:
            cell.alignment = cell.alignment.copy(wrap_text=True)

    _autosize_columns(ws_us, max_width=70)

    # -------------------------
    # Sheet 3: Open Questions (optional)
    # -------------------------
    ws_oq = wb.create_sheet("Open Questions")
    ws_oq.append(["Open Question"])

    for q in (backlog.get("open_questions") or []):
        s = str(q or "").strip()
        if s:
            ws_oq.append([s])

    _autosize_columns(ws_oq)

    return wb
