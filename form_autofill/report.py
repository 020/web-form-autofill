"""Logging and reporting: permanent ledger, per-run CSV, and a marked-up copy of the workbook."""
from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import DRY_RUN, FAILURES, LEDGERED, NEEDS_CHECK, SUBMITTED, RowResult

RUN_FIELDS = ["excel_row", "status", "reference", "message", "screenshot", "timestamp", "row_key"]
LEDGER_FIELDS = ["run_id", "timestamp", "excel_row", "row_key", "status", "reference", "message", "screenshot"]

_FILLS = {
    "good": PatternFill("solid", fgColor="C6EFCE"),
    "bad": PatternFill("solid", fgColor="FFC7CE"),
    "check": PatternFill("solid", fgColor="FFD966"),
    "idle": PatternFill("solid", fgColor="E7E6E6"),
    "dry": PatternFill("solid", fgColor="DDEBF7"),
}


class Ledger:
    """Append-only history of every real attempt. Lets a re-run skip finished rows."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def submitted(self) -> dict[str, dict[str, str]]:
        """Map of row fingerprint -> ledger entry for rows already submitted."""
        done: dict[str, dict[str, str]] = {}
        if not self.path.exists():
            return done
        with self.path.open(newline="", encoding="utf-8") as fh:
            for entry in csv.DictReader(fh):
                if entry.get("status") == SUBMITTED:
                    done[entry["row_key"]] = entry
        return done

    def append(self, run_id: str, result: RowResult) -> None:
        if result.status not in LEDGERED:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        is_new = not self.path.exists()
        with self.path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=LEDGER_FIELDS)
            if is_new:
                writer.writeheader()
            writer.writerow({
                "run_id": run_id, "timestamp": result.timestamp, "excel_row": result.excel_row,
                "row_key": result.key, "status": result.status, "reference": result.reference,
                "message": result.message, "screenshot": result.screenshot,
            })


def write_run_csv(path: Path, results: list[RowResult]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=RUN_FIELDS)
        writer.writeheader()
        for r in results:
            writer.writerow({
                "excel_row": r.excel_row, "status": r.status, "reference": r.reference,
                "message": r.message, "screenshot": r.screenshot,
                "timestamp": r.timestamp, "row_key": r.key,
            })


def _fill_for(status: str) -> PatternFill:
    if status == SUBMITTED:
        return _FILLS["good"]
    if status == NEEDS_CHECK:
        return _FILLS["check"]
    if status in FAILURES:
        return _FILLS["bad"]
    if status == DRY_RUN:
        return _FILLS["dry"]
    return _FILLS["idle"]          # SKIPPED, NOT_ATTEMPTED


def write_results_workbook(src: Path, dest: Path, sheet: str | None, results: list[RowResult]) -> None:
    """Save a copy of the input with status columns added. The original is never touched."""
    wb = load_workbook(src)
    ws = wb[sheet] if sheet else wb.active

    last_col = max((c.column for c in ws[1] if c.value not in (None, "")), default=1)
    headers = ["Status", "Reference", "Message", "Processed At", "Screenshot"]
    first_new = last_col + 1
    header_font = Font(bold=True)
    for offset, title in enumerate(headers):
        cell = ws.cell(row=1, column=first_new + offset, value=title)
        cell.font = header_font

    total_cols = last_col + len(headers)
    for r in results:
        values = [r.status, r.reference, r.message, r.timestamp, r.screenshot]
        for offset, value in enumerate(values):
            ws.cell(row=r.excel_row, column=first_new + offset, value=value)
        fill = _fill_for(r.status)
        if r.status in FAILURES:                      # highlight the whole row
            for col in range(1, total_cols + 1):
                ws.cell(row=r.excel_row, column=col).fill = fill
        else:
            ws.cell(row=r.excel_row, column=first_new).fill = fill
        ws.cell(row=r.excel_row, column=first_new + 2).alignment = Alignment(wrap_text=True, vertical="top")

    for offset, width in enumerate([15, 14, 60, 20, 26]):
        ws.column_dimensions[get_column_letter(first_new + offset)].width = width
    ws.freeze_panes = "A2"

    dest.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dest)
    wb.close()
