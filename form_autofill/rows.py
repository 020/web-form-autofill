"""Read spreadsheet rows, normalise the values and check them before any browser work."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from .config import Config, FieldSpec

TRUTHY = {"yes", "y", "true", "1", "x", "on"}
FALSY = {"no", "n", "false", "0", "off"}


class InputError(Exception):
    """The workbook cannot be used (missing file, sheet or columns)."""


@dataclass
class Row:
    excel_row: int            # row number as staff see it in Excel (header is row 1)
    values: dict[str, str]    # normalised text, keyed by spreadsheet column
    key: str                  # fingerprint of the data, used to avoid double submission


def parse_date(text: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def is_truthy(text: str) -> bool:
    return text.strip().lower() in TRUTHY


def _normalise(value: object, spec: FieldSpec) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):                      # Excel TRUE / FALSE
        text = "yes" if value else "no"
    elif isinstance(value, datetime):                # check before date (subclass)
        text = value.date().isoformat()
    elif isinstance(value, date):
        text = value.isoformat()
    elif isinstance(value, (int, float)):
        number = int(value) if float(value).is_integer() else value
        text = str(number)
        if spec.zfill and isinstance(number, int):   # Excel stores 0800 as 800
            text = text.zfill(spec.zfill)
    else:
        text = str(value).strip()

    if spec.type == "date":
        parsed = parse_date(text)
        if parsed:
            text = parsed.isoformat()
    if spec.choices:
        canonical = {c.lower(): c for c in spec.choices}.get(text.lower())
        if canonical:
            text = canonical
    return text


def make_key(values: dict[str, str]) -> str:
    payload = json.dumps(values, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def read_rows(path: str | Path, config: Config) -> list[Row]:
    path = Path(path)
    if not path.exists():
        raise InputError(f"Workbook not found: {path}")
    try:
        wb = load_workbook(path, data_only=True, read_only=True)
    except Exception as exc:  # corrupt file, wrong format, file locked by Excel
        raise InputError(f"Could not open {path.name}: {exc}") from None

    try:
        if config.sheet:
            if config.sheet not in wb.sheetnames:
                raise InputError(
                    f"Sheet '{config.sheet}' not found. Sheets in file: {', '.join(wb.sheetnames)}"
                )
            ws = wb[config.sheet]
        else:
            ws = wb.active

        row_iter = ws.iter_rows(values_only=True)
        header = next(row_iter, None)
        if not header:
            raise InputError("The sheet is empty")

        index = {
            str(h).strip().lower(): i
            for i, h in enumerate(header)
            if h is not None and str(h).strip()
        }
        missing = [s.column for s in config.fields if s.column.strip().lower() not in index]
        if missing:
            raise InputError("Missing column(s) in sheet: " + ", ".join(missing))

        rows: list[Row] = []
        for excel_row, cells in enumerate(row_iter, start=2):
            values: dict[str, str] = {}
            for spec in config.fields:
                pos = index[spec.column.strip().lower()]
                raw = cells[pos] if pos < len(cells) else None
                values[spec.column] = _normalise(raw, spec)
            if not any(values.values()):             # skip fully blank rows
                continue
            rows.append(Row(excel_row, values, make_key(values)))
        return rows
    finally:
        wb.close()


def validate_row(row: Row, config: Config) -> list[str]:
    """Return a list of problems. An empty list means the row is safe to send."""
    problems: list[str] = []
    for spec in config.fields:
        value = row.values[spec.column]
        if not value:
            if spec.required:
                problems.append(f"{spec.column} is required")
            continue
        if spec.pattern and not re.search(spec.pattern, value):
            problems.append(spec.message or f"{spec.column} '{value}' is not in the expected format")
        if spec.choices and value not in spec.choices:
            problems.append(f"{spec.column} '{value}' is not one of: {', '.join(spec.choices)}")
        if spec.type == "date" and parse_date(value) is None:
            problems.append(f"{spec.column} '{value}' is not a valid date")
        if spec.type == "checkbox" and value.lower() not in TRUTHY | FALSY:
            problems.append(f"{spec.column} '{value}' should be Yes or No")
    return problems
