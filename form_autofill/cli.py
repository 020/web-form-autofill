"""Command line entry point: orchestrates reading, checking, submitting and reporting."""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from collections import Counter
from datetime import datetime
from pathlib import Path

from .browser import BrowserSetupError, FormFiller
from .config import ConfigError, load_config
from .models import (FAILURES, INVALID, NEEDS_CHECK, NOT_ATTEMPTED, SKIPPED,
                     SUBMITTED, RowResult)
from .report import Ledger, write_results_workbook, write_run_csv
from .rows import InputError, read_rows, validate_row


def _size(text: str) -> tuple[int, int]:
    try:
        w, h = text.lower().split("x")
        return int(w), int(h)
    except ValueError:
        raise argparse.ArgumentTypeError("use WIDTHxHEIGHT, for example 1100x600") from None


def build_parser() -> argparse.ArgumentParser:
    
    p = argparse.ArgumentParser(
        prog="form_autofill",
        description="Read each row of an Excel sheet, fill in and submit a web form, log the result. "
                    "Stops and flags any row that fails.",
    )
    p.add_argument("--user-data-dir", help="Reuse an existing Chrome profile folder to avoid cold starts")
    p.add_argument("workbook", help="Excel file (.xlsx) holding one record per row")
    p.add_argument("--config", required=True, help="TOML file describing the form (see config.demo.toml)")
    p.add_argument("--url", help="Override the form URL from the config")
    p.add_argument("--on-error", choices=["stop", "continue"], default="stop",
                   help="stop (default): halt at the first failed row. continue: flag it and carry on")
    p.add_argument("--dry-run", action="store_true", help="Fill each form but do not press submit")
    p.add_argument("--limit", type=int, help="Only process the first N data rows")
    p.add_argument("--ignore-ledger", action="store_true",
                   help="Do not skip rows that were already submitted in earlier runs")
    p.add_argument("--browser", choices=["chromium", "msedge", "chrome"], default="chromium",
                   help="chromium (downloaded by Playwright, default) or msedge / chrome (already installed)")
    p.add_argument("--browser-path", metavar="EXE",
                   help="Path to a chrome.exe you downloaded yourself (when Playwright cannot download one)")
    p.add_argument("--timeout", type=int, metavar="MS",
                   help="Wait up to this long for each browser step (overrides timeout_ms in the config)")
    p.add_argument("--viewport", type=_size, default=(1100, 760), metavar="WxH",
                   help="Page size in pixels (default 1100x760). Use a shorter one such as 1100x600 on a small screen")
    p.add_argument("--zoom", type=int, default=100, metavar="PERCENT",
                   help="Shrink or enlarge the page, e.g. 80 so the whole form fits on a small screen")
    p.add_argument("--headed", action="store_true", help="Show the browser window")
    p.add_argument("--slow-mo", type=int, default=0, metavar="MS", help="Pause between browser actions")
    p.add_argument("--row-pause", type=int, default=0, metavar="MS",
                   help="Keep each result on screen this long before the next row")
    p.add_argument("--video-dir", help="Record a video of the run into this folder")
    p.add_argument("--output-dir", default="output", help="Where logs and reports go (default: output)")
    return p


def _line(r: RowResult) -> str:
    detail = r.reference if r.status == SUBMITTED and r.reference else r.message
    return f"  row {r.excel_row:>3}  {r.status:<13} {detail}"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_dir = Path(args.output_dir)
    workbook = Path(args.workbook)

    try:
        config = load_config(args.config)
        if args.timeout:
            config = replace(config, portal=replace(config.portal, timeout_ms=args.timeout))
        rows = read_rows(workbook, config)
    except (ConfigError, InputError) as exc:
        print(f"Setup problem: {exc}", file=sys.stderr)
        return 2
    if args.limit is not None:
        rows = rows[: args.limit]
    if not rows:
        print("No data rows found in the sheet.", file=sys.stderr)
        return 2

    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    ledger = Ledger(out_dir / "ledger.csv")
    already = {} if args.ignore_ledger else ledger.submitted()
    mode = "DRY RUN, " if args.dry_run else ""
    print(f"Run {run_id}: {len(rows)} row(s) from {workbook.name}  ({mode}on error: {args.on_error})")

    filler = FormFiller(
        config, out_dir / "screenshots", url=args.url, headed=args.headed, slow_mo=args.slow_mo,
        row_pause=args.row_pause, browser=args.browser,
        browser_path=args.browser_path, zoom=args.zoom,
        viewport=args.viewport,
        video_dir=Path(args.video_dir) if args.video_dir else None,
    )
    results: list[RowResult] = []
    stopped_at: int | None = None
    interrupted = False

    try:
        for row in rows:
            if row.key in already:
                prior = already[row.key]
                result = RowResult(
                    row.excel_row, row.key, SKIPPED,
                    f"Identical data already submitted (run {prior['run_id']}, ref {prior['reference'] or 'n/a'})",
                )
            else:
                problems = validate_row(row, config)
                if problems:
                    result = RowResult(row.excel_row, row.key, INVALID, "; ".join(problems))
                else:
                    result = filler.submit_row(row, dry_run=args.dry_run)
                    # Remember it straight away so a duplicate row further down is caught too.
                    if result.status == SUBMITTED:
                        already[row.key] = {"run_id": run_id, "reference": result.reference}

            results.append(result)
            ledger.append(run_id, result)
            print(_line(result), flush=True)

            if result.status in FAILURES and (args.on_error == "stop" or result.status == NEEDS_CHECK):
                stopped_at = row.excel_row
                break
    except KeyboardInterrupt:
        interrupted = True
    except BrowserSetupError as exc:
        print(f"Setup problem: {exc}", file=sys.stderr)
        return 2
    finally:
        filler.close()

    reason = "Run interrupted"
    if stopped_at is not None:
        reason = f"Run stopped at row {stopped_at}"
    for row in rows[len(results):]:
        results.append(RowResult(row.excel_row, row.key, NOT_ATTEMPTED, f"{reason}, row not attempted"))

    run_csv = out_dir / f"run_{run_id}.csv"
    results_xlsx = out_dir / f"{workbook.stem}_results_{run_id}.xlsx"
    write_run_csv(run_csv, results)
    write_results_workbook(workbook, results_xlsx, config.sheet, results)

    counts = Counter(r.status for r in results)
    print("\nSummary: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    flagged = [r for r in results if r.status in FAILURES]
    if flagged:
        print("Flagged for review:")
        for r in flagged:
            print(_line(r))
    if stopped_at is not None:
        print(f"\nStopped at row {stopped_at}. Fix it in the spreadsheet and run the same command again:"
              "\nrows already submitted are skipped, so nothing is entered twice.")
    print(f"\nLog:      {run_csv}\nWorkbook: {results_xlsx}\nLedger:   {ledger.path}")

    if interrupted:
        return 130
    return 1 if flagged else 0


if __name__ == "__main__":
    raise SystemExit(main())
