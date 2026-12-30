"""End-to-end tests: real Chromium against the demo portal."""
import csv

from openpyxl import load_workbook

from form_autofill.cli import main

from conftest import CONFIG, ROOT, run_messages, run_statuses

BAD_ROWS = {6, 10, 12, 13, 15}
GOOD_ROWS = {2, 3, 4, 5, 7, 8, 9, 11, 14, 16}


def run(workbook, portal, out, *extra, config=CONFIG):
    return main([str(workbook), "--config", str(config), "--url", portal.url,
                 "--output-dir", str(out), *extra])


def test_stops_at_first_failure_and_flags_it(workbook, portal, tmp_path):
    out = tmp_path / "out"
    assert run(workbook, portal, out) == 1
    status = run_statuses(out)
    assert {r for r, s in status.items() if s == "SUBMITTED"} == {2, 3, 4, 5}
    assert status[6] == "INVALID"
    assert {r for r, s in status.items() if s == "NOT_ATTEMPTED"} == set(range(7, 17))
    assert len(portal.store.all()) == 4                       # nothing after the failure was sent


def test_continue_mode_flags_every_bad_row(workbook, portal, tmp_path):
    out = tmp_path / "out"
    assert run(workbook, portal, out, "--on-error", "continue") == 1
    status = run_statuses(out)
    assert {r for r, s in status.items() if s == "SUBMITTED"} == GOOD_ROWS
    assert {r for r, s in status.items() if s not in ("SUBMITTED",)} == BAD_ROWS
    assert status[10] == "REJECTED" and status[12] == "REJECTED" and status[13] == "REJECTED"
    assert status[6] == "INVALID" and status[15] == "INVALID"
    messages = run_messages(out)
    assert "already registered" in messages[10]
    assert "not valid for WA" in messages[12]
    assert "Monday to Friday" in messages[13]
    assert len(portal.store.all()) == 10
    assert any(p.suffix == ".png" for p in (out / "screenshots").iterdir())


def test_leading_zero_postcode_reaches_the_portal(workbook, portal, tmp_path):
    run(workbook, portal, tmp_path / "out", "--on-error", "continue")
    darwin = [r for r in portal.store.all() if r["suburb"] == "Darwin"]
    assert darwin and darwin[0]["postcode"] == "0800"


def test_results_workbook_marks_rows_and_leaves_original_alone(workbook, portal, tmp_path):
    before = workbook.read_bytes()
    out = tmp_path / "out"
    run(workbook, portal, out, "--on-error", "continue")
    assert workbook.read_bytes() == before
    result = sorted(out.glob("clients_results_*.xlsx"))[-1]
    ws = load_workbook(result)["Clients"]
    assert ws["L2"].value == "SUBMITTED" and ws["M2"].value == "CL-000001"
    assert ws["L10"].value == "REJECTED"
    assert ws["A10"].fill.fgColor.rgb.endswith("FFC7CE")       # whole row highlighted


def test_fix_and_rerun_never_enters_a_row_twice(workbook, portal, tmp_path):
    out = tmp_path / "out"
    assert run(workbook, portal, out) == 1                     # stops at row 6

    wb = load_workbook(workbook)
    wb["Clients"]["B6"] = "eleni.papas@example.com"            # staff fix the email
    wb.save(workbook)

    assert run(workbook, portal, out) == 1                     # now stops at row 10
    status = run_statuses(out)
    assert {r for r, s in status.items() if s == "SKIPPED"} == {2, 3, 4, 5}
    assert {r for r, s in status.items() if s == "SUBMITTED"} == {6, 7, 8, 9}
    assert status[10] == "REJECTED"
    emails = [r["email"] for r in portal.store.all()]
    assert len(emails) == len(set(emails)) == 8                # no duplicates anywhere


def test_dry_run_fills_but_never_submits(workbook, portal, tmp_path):
    out = tmp_path / "out"
    assert run(workbook, portal, out, "--dry-run", "--limit", "3") == 0
    assert set(run_statuses(out).values()) == {"DRY_RUN"}
    assert portal.store.all() == []
    assert not (out / "ledger.csv").exists()


def test_broken_selector_is_an_error_and_sends_nothing(workbook, portal, tmp_path):
    cfg = tmp_path / "broken.toml"
    cfg.write_text(CONFIG.read_text().replace('"#full_name"', '"#full_nme"')
                   .replace("timeout_ms = 20000", "timeout_ms = 1500"))
    out = tmp_path / "out"
    assert run(workbook, portal, out, "--limit", "2", config=cfg) == 1
    status = run_statuses(out)
    assert status[2] == "ERROR" and status[3] == "NOT_ATTEMPTED"
    assert "before submitting" in run_messages(out)[2]
    assert portal.store.all() == []


def test_unclear_outcome_after_submit_always_halts(workbook, portal, tmp_path):
    """Portal accepts the row but we cannot see the confirmation: must stop, even in continue mode."""
    cfg = tmp_path / "blind.toml"
    cfg.write_text(CONFIG.read_text().replace('"#confirmation"', '"#no-such-banner"')
                   .replace("timeout_ms = 20000", "timeout_ms = 1500"))
    out = tmp_path / "out"
    assert run(workbook, portal, out, "--on-error", "continue", "--limit", "3", config=cfg) == 1
    status = run_statuses(out)
    assert status[2] == "NEEDS_CHECK"
    assert status[3] == status[4] == "NOT_ATTEMPTED"
    assert len(portal.store.all()) == 1                        # it really was submitted once
    with (out / "ledger.csv").open(newline="", encoding="utf-8") as fh:
        assert [r["status"] for r in csv.DictReader(fh)] == ["NEEDS_CHECK"]


def test_setup_problems_exit_with_code_2(workbook, tmp_path, capsys):
    assert main([str(workbook), "--config", str(tmp_path / "nope.toml")]) == 2
    assert main([str(tmp_path / "nope.xlsx"), "--config", str(CONFIG)]) == 2
    assert "Setup problem" in capsys.readouterr().err


def test_plain_html_form_gives_the_same_results_without_a_server(workbook, tmp_path, chromium_available):
    class Static:
        url = (ROOT / "demo_form" / "index.html").resolve().as_uri()

    out = tmp_path / "out"
    assert run(workbook, Static, out, "--on-error", "continue") == 1
    status = run_statuses(out)
    assert {r for r, s in status.items() if s == "SUBMITTED"} == GOOD_ROWS
    assert {r for r, s in status.items() if s != "SUBMITTED"} == BAD_ROWS
    messages = run_messages(out)
    assert "already registered" in messages[10]
    assert "not valid for WA" in messages[12]
    assert "Monday to Friday" in messages[13]


def test_stall_before_submit_is_retried_without_duplicating(workbook, portal, tmp_path, monkeypatch):
    """A one-off stall while filling is retried on a fresh page. Nothing was sent, so it is safe."""
    from form_autofill import browser
    original = browser.FormFiller._fill
    calls = {"n": 0}

    def flaky(page, spec, value):
        calls["n"] += 1
        if calls["n"] == 3:                      # fail once, part-way through the first attempt
            raise RuntimeError("simulated stall")
        return original(page, spec, value)

    monkeypatch.setattr(browser.FormFiller, "_fill", staticmethod(flaky))
    out = tmp_path / "out"
    assert run(workbook, portal, out, "--limit", "1") == 0
    assert run_statuses(out) == {2: "SUBMITTED"}
    assert len(portal.store.all()) == 1
