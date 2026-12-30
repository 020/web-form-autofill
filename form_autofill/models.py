"""Shared result types and status names."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

SUBMITTED = "SUBMITTED"          # portal confirmed the submission
INVALID = "INVALID"              # row failed our own checks, nothing was sent
REJECTED = "REJECTED"            # portal refused the submission and said why
ERROR = "ERROR"                  # automation failed before submit was pressed
NEEDS_CHECK = "NEEDS_CHECK"      # submit pressed, outcome unknown: a human must look
SKIPPED = "SKIPPED"              # identical row already submitted in an earlier run
NOT_ATTEMPTED = "NOT_ATTEMPTED"  # run stopped before this row
DRY_RUN = "DRY_RUN"              # form filled but deliberately not submitted

FAILURES = {INVALID, REJECTED, ERROR, NEEDS_CHECK}
# Outcomes worth keeping in the permanent ledger (real attempts only).
LEDGERED = {SUBMITTED, INVALID, REJECTED, ERROR, NEEDS_CHECK}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class RowResult:
    excel_row: int
    key: str
    status: str
    message: str = ""
    reference: str = ""
    screenshot: str = ""
    timestamp: str = field(default_factory=_now)
