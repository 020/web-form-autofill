"""One-command demo: run the form filler against the sample file.

    python demo.py                      stop at the first failed row (default)
    python demo.py --on-error continue  flag every bad row and carry on
    python demo.py --slow-mo 800        even slower
    python demo.py --fast               headless and instant
    python demo.py --server             use the Python demo portal instead of the plain HTML form

By default it fills in demo_form/index.html, a plain web page with no server behind it.
The browser is visible and paced so a person can follow each field.
Any extra options are passed straight to form_autofill.
"""
from __future__ import annotations

import shutil
import sys
import threading
from pathlib import Path

from demo_portal.server import make_server
from form_autofill.cli import main as run_filler

ROOT = Path(__file__).parent
OUT = ROOT / "output" / "demo"


def main() -> int:
    extra = sys.argv[1:]
    use_server = "--server" in extra
    if use_server:
        extra.remove("--server")
    if "--fast" in extra:                       # headless and instant, for quick checks
        extra.remove("--fast")
    else:                                       # default: slow enough for a human to follow
        if "--headed" not in extra:
            extra.append("--headed")
        if "--slow-mo" not in extra:
            extra += ["--slow-mo", "400"]
        if "--row-pause" not in extra:
            extra += ["--row-pause", "1500"]

    shutil.rmtree(OUT, ignore_errors=True)      # fresh ledger every time, so the demo is repeatable
    server = None
    if use_server:
        server = make_server("127.0.0.1", 0, OUT / "portal_data.json")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_address[1]}/register"
    else:
        url = (ROOT / "demo_form" / "index.html").resolve().as_uri()
    print(f"Form: {url}\n")
    try:
        code = run_filler([
            str(ROOT / "sample_data" / "clients.xlsx"),
            "--config", str(ROOT / "config.demo.toml"),
            "--url", url,
            "--output-dir", str(OUT),
            *extra,
        ])
        if server:
            print(f"\nThe portal now holds {len(server.store.all())} registration(s).")
        return code
    finally:
        if server:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
