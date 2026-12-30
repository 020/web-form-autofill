"""Find out which way of opening a browser works on this PC.

    python check_browser.py              tries Edge and Chrome
    python check_browser.py msedge       tries only Edge

Nothing is submitted anywhere. It just opens a blank test page in each style
and prints OK or FAIL, so we know which launch method to use.
"""
import shutil
import sys
import tempfile
from importlib.metadata import version

from playwright.sync_api import sync_playwright

PAGE = "data:text/html,<h1>browser check</h1>"
FLAGS = ["--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync"]


def first_line(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    return text[0][:140] if text else type(exc).__name__


def attempt(name, fn):
    try:
        info = fn()
        print(f"  OK    {name}  {info or ''}")
        return True
    except Exception as exc:
        print(f"  FAIL  {name}: {first_line(exc)}")
        return False


def main(channels):
    print(f"Playwright {version('playwright')}   (if it stops for good, press Ctrl+C)")
    with sync_playwright() as pw:
        for channel in channels:
            print(f"\nChannel: {channel}")
            opts = {"timeout": 20000}
            if channel != "chromium":
                opts["channel"] = channel

            def plain_page():
                b = pw.chromium.launch(**opts)
                try:
                    p = b.new_page(); p.goto(PAGE); return f"(browser {b.version})"
                finally:
                    b.close()

            def context_page():
                b = pw.chromium.launch(**opts)
                try:
                    c = b.new_context(viewport={"width": 1100, "height": 760})
                    p = c.new_page(); p.goto(PAGE); return ""
                finally:
                    b.close()

            def flags_context():
                b = pw.chromium.launch(args=FLAGS, **opts)
                try:
                    c = b.new_context(); p = c.new_page(); p.goto(PAGE); return ""
                finally:
                    b.close()

            def persistent():
                profile = tempfile.mkdtemp(prefix="check_browser_")
                try:
                    c = pw.chromium.launch_persistent_context(profile, args=FLAGS, **opts)
                    try:
                        p = c.pages[0] if c.pages else c.new_page(); p.goto(PAGE); return ""
                    finally:
                        c.close()
                finally:
                    shutil.rmtree(profile, ignore_errors=True)   # Windows can keep files locked briefly

            attempt("A  browser.new_page()", plain_page)
            attempt("B  new_context() + new_page()   (what the tool uses now)", context_page)
            attempt("C  extra launch flags + new_context()", flags_context)
            attempt("D  temporary profile (persistent context)", persistent)


if __name__ == "__main__":
    main(sys.argv[1:] or ["msedge", "chrome"])
