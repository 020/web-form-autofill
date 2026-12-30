"""Unit tests for config, reading and validation. No browser needed."""
from datetime import date

import pytest
from openpyxl import Workbook

from form_autofill.config import ConfigError, load_config
from form_autofill.rows import InputError, read_rows, validate_row

from conftest import CONFIG, SAMPLE


@pytest.fixture
def config():
    return load_config(CONFIG)


def test_sample_rows_are_read_with_excel_row_numbers(config):
    rows = read_rows(SAMPLE, config)
    assert [r.excel_row for r in rows] == list(range(2, 17))


def test_excel_quirks_are_normalised(config):
    rows = {r.excel_row: r for r in read_rows(SAMPLE, config)}
    assert rows[16].values["Postcode"] == "0800"            # leading zero restored
    assert rows[8].values["Start Date"] == "2027-02-08"     # DD/MM/YYYY text parsed
    assert rows[2].values["Start Date"] == "2027-02-01"     # real date cell
    assert rows[2].values["Postcode"] == "6160"             # number written as text


def test_expected_rows_fail_preflight(config):
    rows = read_rows(SAMPLE, config)
    bad = {r.excel_row: validate_row(r, config) for r in rows if validate_row(r, config)}
    assert set(bad) == {6, 15}                               # the other three need the portal
    assert "Email" in bad[6][0]
    assert bad[15] == ["Full Name is required"]


def test_row_key_is_stable_and_changes_with_data(config):
    first = {r.excel_row: r.key for r in read_rows(SAMPLE, config)}
    again = {r.excel_row: r.key for r in read_rows(SAMPLE, config)}
    assert first == again
    assert len(set(first.values())) == len(first)


def _book(tmp_path, header, rows, sheet="Clients"):
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append(header)
    for r in rows:
        ws.append(r)
    path = tmp_path / "t.xlsx"
    wb.save(path)
    return path


def test_blank_rows_are_skipped_and_headers_are_forgiving(tmp_path, config):
    header = [f.column.upper() + " " for f in config.fields]        # wrong case, trailing space
    blank = [None] * len(header)
    full = ["A Person", "a@example.com", "08 5550 0000", None, "Perth", "wa", 6000,
            "process audit", date(2027, 2, 1), None, None]
    path = _book(tmp_path, header, [blank, full])
    rows = read_rows(path, config)
    assert len(rows) == 1 and rows[0].excel_row == 3
    assert rows[0].values["State"] == "WA"                   # canonical spelling
    assert rows[0].values["Service"] == "Process Audit"
    assert validate_row(rows[0], config) == []


def test_missing_column_is_reported_by_name(tmp_path, config):
    path = _book(tmp_path, ["Full Name", "Email"], [["x", "y"]])
    with pytest.raises(InputError, match="Missing column.*Phone"):
        read_rows(path, config)


def test_wrong_sheet_and_missing_file(tmp_path, config):
    path = _book(tmp_path, ["Full Name"], [["x"]], sheet="Other")
    with pytest.raises(InputError, match="Sheet 'Clients' not found"):
        read_rows(path, config)
    with pytest.raises(InputError, match="not found"):
        read_rows(tmp_path / "nope.xlsx", config)


def test_invalid_values_are_all_reported(config):
    from form_autofill.rows import Row
    values = {s.column: "" for s in config.fields}
    values.update({"Email": "nope", "Phone": "12", "State": "XX", "Start Date": "31/02/2027",
                   "Updates": "maybe", "Postcode": "60"})
    problems = validate_row(Row(2, values, "k"), config)
    text = " | ".join(problems)
    for expected in ("Full Name is required", "Email address", "Phone must", "State 'XX'",
                     "not a valid date", "Yes or No", "Postcode must"):
        assert expected in text


def test_config_errors(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml")
    bad = tmp_path / "bad.toml"
    bad.write_text("[portal]\nurl='x'\n")
    with pytest.raises(ConfigError, match="submit_selector"):
        load_config(bad)
    good = CONFIG.read_text()
    broken_regex = tmp_path / "regex.toml"
    broken_regex.write_text(good.replace(r"'^\d{4}$'", "'('"))
    with pytest.raises(ConfigError, match="bad regex"):
        load_config(broken_regex)
