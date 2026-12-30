import csv
import shutil
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from demo_portal.server import make_server  # noqa: E402

CONFIG = ROOT / "config.demo.toml"
SAMPLE = ROOT / "sample_data" / "clients.xlsx"


@pytest.fixture(scope="session")
def chromium_available():
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as pw:
            pw.chromium.launch().close()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"Chromium not available: {exc}")


@pytest.fixture
def portal(tmp_path, chromium_available):
    server = make_server("127.0.0.1", 0, tmp_path / "portal.json")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_address[1]}/register"
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def workbook(tmp_path):
    dest = tmp_path / "clients.xlsx"
    shutil.copy(SAMPLE, dest)
    return dest


def run_statuses(out_dir: Path) -> dict[int, str]:
    """Row -> status from the newest per-run CSV."""
    latest = sorted(out_dir.glob("run_*.csv"))[-1]
    with latest.open(newline="", encoding="utf-8") as fh:
        return {int(r["excel_row"]): r["status"] for r in csv.DictReader(fh)}


def run_messages(out_dir: Path) -> dict[int, str]:
    latest = sorted(out_dir.glob("run_*.csv"))[-1]
    with latest.open(newline="", encoding="utf-8") as fh:
        return {int(r["excel_row"]): r["message"] for r in csv.DictReader(fh)}
