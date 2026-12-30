# Automatic Web Form Entry

Stop re-typing spreadsheet rows into a website. This tool reads each row of an Excel file, fills in the web form, submits it, and logs the result. If a row fails, it stops and flags exactly which row and why.

![Demo: the script filling in the form row by row](docs/demo.gif)

Built with Python, Playwright and openpyxl. The demo runs entirely on your machine against a fake client portal and synthetic data.

## The problem

Staff copy the same details from a spreadsheet into a portal, one form at a time. It is slow, boring, and one slip creates a bad record or a duplicate. The usual failure is not the typing, it is not knowing which rows made it in when something goes wrong halfway.

## What it does

1. **Reads** every row from the Excel sheet (header in row 1).
2. **Checks** each row before the browser is touched: required fields, email and phone format, allowed dropdown values, valid dates. It also repairs common Excel damage, such as the postcode `0800` turning into `800`.
3. **Fills and submits** the form in a real browser, then waits for the portal to confirm or reject.
4. **Logs** every result, with the portal's reference number or the exact error message.
5. **Stops and flags** the first row that fails. Fix it, run the same command again, and it carries on without re-entering anything that already went through.

After each run you get a copy of your spreadsheet with a Status, Reference and Message column added and failed rows highlighted. The original file is never changed.

![Results workbook with failed rows highlighted](docs/results-workbook.png)

## Try the demo

Requires Python 3.11 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows. On macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

python demo.py                          # stops at the first failed row (row 6)
python demo.py --browser msedge         # use Edge already on your PC (no browser download)
python demo.py --on-error continue      # flags every bad row and carries on
python demo.py --slow-mo 800            # even slower
python demo.py --server                 # use the Python demo portal instead of the plain HTML form
python demo.py --fast                   # headless and instant
```

On Windows you can also double-click `run_demo.bat`.

By default `demo.py` opens a visible browser, types at a human pace (`--slow-mo 400`) and holds each result on screen for 1.5 seconds (`--row-pause 1500`). Both can be changed.

`demo.py` fills in `demo_form/index.html`, a plain web page with no server behind it, using `sample_data/clients.xlsx`. That page keeps its entries in the browser only and applies the same rules as a real portal (duplicate emails, postcode against state, weekday-only dates). Because it is just a file, you can also host it on GitHub Pages or your own site as a live "try it" page. Add `--server` to run against the Python demo portal instead. The sample file has 15 synthetic rows and 5 of them are broken on purpose, each in a different way (see the Notes sheet in the workbook):

| Row | Problem | Caught by |
|-----|---------|-----------|
| 6 | Email has no @ | The tool's own checks, nothing sent |
| 10 | Email already registered in row 3 | The portal (only it knows) |
| 12 | Postcode 3000 with State WA | The portal |
| 13 | Start date is a Saturday | The portal |
| 15 | Full Name blank | The tool's own checks |

Expected result with `--on-error continue`: 10 submitted, 5 flagged.

### The fix-and-resume workflow

This one needs the Python portal, because it keeps its records between runs (the plain HTML form starts empty each time the browser closes). Run the portal in one terminal and the tool in another so the portal keeps its data between runs.

```bash
python -m demo_portal --reset                       # terminal 1
python -m form_autofill sample_data/clients.xlsx --config config.demo.toml   # terminal 2
```

The first run submits rows 2 to 5, then stops at row 6 and says why. Correct the email in the spreadsheet and run the same command again. Rows 2 to 5 are reported as `SKIPPED` (already submitted), row 6 now goes through, and the run stops at the next real problem, row 10. Nothing is ever entered twice.

To start the demo over, delete the `output` folder and restart the portal with `--reset`. (The ledger remembers what was submitted, so a fresh portal with an old ledger would wrongly skip rows.)

### If the browser download is blocked

On work networks, `playwright install chromium` can fail with a certificate error because HTTPS traffic is inspected. Two ways around it:

1. **Download the browser file yourself.** The error message prints the exact address, for example `https://cdn.playwright.dev/builds/cft/<version>/win64/chrome-win64.zip`. Open it in Edge (Edge trusts your company certificate), unzip it somewhere, then point the tool at the file:

```bash
python demo.py --browser-path C:\tools\chrome-win64\chrome.exe
python -m form_autofill sample_data/clients.xlsx --config config.demo.toml --browser-path C:\tools\chrome-win64\chrome.exe
```

2. **Use Edge already on the PC** with `--browser msedge`. This works on many machines, but company-managed Edge can refuse to be automated, in which case use option 1.

`python check_browser.py` shows which launch styles work on your PC.

## Statuses

| Status | Meaning |
|--------|---------|
| `SUBMITTED` | The portal confirmed it. The reference number is logged. |
| `INVALID` | The row failed the tool's own checks. Nothing was sent. |
| `REJECTED` | The portal refused the row and said why. The message is logged and a screenshot saved. |
| `ERROR` | The form could not be completed before submit (for example a field was missing from the page). Nothing was sent. |
| `NEEDS_CHECK` | Submit was pressed but no clear confirmation or error appeared. The portal may have accepted it. A person must check before the row is run again. |
| `SKIPPED` | Identical data was already submitted earlier. |
| `NOT_ATTEMPTED` | The run stopped before reaching this row. |
| `DRY_RUN` | The form was filled but deliberately not submitted. |

## Safety rules built in

- **Stop by default.** The first failure halts the run, so one bad assumption cannot spread across hundreds of rows. Use `--on-error continue` when you would rather collect every problem in one pass.
- **No duplicate entries.** Every successful row is recorded in `output/ledger.csv` against a fingerprint of its data. Re-running skips rows already done, and identical rows within one sheet are only entered once. Use `--ignore-ledger` to override.
- **Safe retries.** If the page stalls while a row is being filled in, before submit is pressed, the row is retried once on a fresh page. After submit is pressed it is never repeated.
- **Unknown outcomes always halt.** If the tool cannot tell whether a submission worked, it stops even in `continue` mode and never retries on its own, because a retry is how duplicates get created.
- **Rehearse first.** `--dry-run` fills every form without pressing submit.
- **Evidence.** Screenshots of failures, an optional video per row (`--video-dir`), and a permanent ledger.

## Using it on a different website

Copy `config.demo.toml` and edit it. No Python is needed for a typical form.

```toml
[portal]
url = "https://portal.example.com/new-client"
submit_selector = "button[type=submit]"
success_selector = ".alert-success"
error_selector = ".alert-danger, .field-error"

[[fields]]
column = "Email"            # header in your spreadsheet
selector = "#email"         # CSS selector of the form control
required = true
pattern = '^[^@\s]+@[^@\s]+\.[^@\s]+$'
```

Field types are `text`, `select`, `checkbox` and `date`. Dropdowns are chosen by their visible label. Dates can be real Excel dates or text such as `31/01/2027`.

## Command reference

```
python -m form_autofill WORKBOOK --config CONFIG [options]

  --on-error stop|continue   stop at first failure (default) or flag and carry on
  --dry-run                  fill forms, do not submit
  --limit N                  only the first N data rows
  --ignore-ledger            do not skip rows already submitted
  --url URL                  override the form address from the config
  --browser NAME             chromium (default), msedge or chrome (use what is installed)
  --headed                   show the browser window
  --timeout MS               wait this long for each browser step (default from the config)
  --viewport WxH             page size in pixels (default 1100x760), e.g. 1100x600 for a small screen
  --zoom PERCENT             shrink the page, e.g. 80, so the whole form fits a small screen
  --slow-mo MS               pause between actions so a human can follow along
  --row-pause MS             keep each result on screen before the next row
  --video-dir DIR            record one video per row
  --output-dir DIR           logs and reports (default: output)
```

Exit codes: `0` all good, `1` one or more rows flagged, `2` setup problem (bad config, missing column, no browser), `130` interrupted.

## Output files

| File | Purpose |
|------|---------|
| `output/ledger.csv` | Permanent history of every real attempt. Drives the skip-if-done logic. |
| `output/run_<time>.csv` | Log of one run, one line per row. |
| `output/<name>_results_<time>.xlsx` | Your spreadsheet with status columns added and failures highlighted. |
| `output/screenshots/` | Full-page screenshot of every failed row. |

## Project layout

```
form_autofill/    the tool (config, rows, browser, report, cli)
demo_form/        plain HTML demo form, no server needed (index.html is the default, index_plain.html is a bare-bones copy)
demo_portal/      Python demo portal with persistent records (python demo.py --server)
sample_data/      synthetic sample workbook and the script that builds it
tests/            20 tests, including end-to-end runs in a real browser
config.demo.toml  example form description
demo.py           one-command demo
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The end-to-end tests drive real Chromium against the demo portal and cover: stop-on-first-failure, continue mode, fix-and-resume with no duplicates, dry run, a broken selector, and the unknown-outcome halt.

## Limits and good practice

- Where a system offers an API, an API is usually the better integration. This tool is for the many portals that do not.
- It does not handle logins, multi-factor prompts or CAPTCHAs out of the box. Those are portal-specific and are scoped per project.
- Only automate portals you are authorised to use, and check their terms. Keep real client data out of public repositories: the sample data here is entirely synthetic.

## Need this for your business?

I build practical automation for small and medium businesses, with fixed prices and full documentation. Contact: contact@020analytics.com

## Licence

MIT
