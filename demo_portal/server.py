"""A small fake client-registration portal, used as the target for the demo.

Standard library only. It has the kinds of rules real portals have, including some
that can only be checked by the server (duplicate email, postcode versus state,
weekday-only dates), so the automation has something realistic to fail against.

All data lives in a local JSON file. Nothing leaves your machine.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import tempfile
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SERVICES = ["Process Audit", "Automation Pilot", "Dashboard Build", "Forecasting"]
STATE_RANGES = {
    "WA": [(6000, 6999)],
    "NSW": [(1000, 2599), (2619, 2899), (2921, 2999)],
    "VIC": [(3000, 3999), (8000, 8999)],
    "QLD": [(4000, 4999), (9000, 9999)],
    "SA": [(5000, 5999)],
    "TAS": [(7000, 7999)],
    "NT": [(800, 899)],
    "ACT": [(2600, 2618), (2900, 2920)],
}
DEFAULT_DATA = Path(__file__).parent / "data" / "registrations.json"


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def all(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))

    def add(self, record: dict) -> str:
        with self._lock:
            records = self.all()
            reference = f"CL-{len(records) + 1:06d}"
            records.append({"reference": reference, **record})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(records, fh, indent=2)
            os.replace(tmp, self.path)
            return reference

    def reset(self) -> None:
        with self._lock:
            if self.path.exists():
                self.path.unlink()


def validate(form: dict[str, str], existing_emails: set[str]) -> dict[str, str]:
    """Return {field: message}. Empty dict means the registration is acceptable."""
    errors: dict[str, str] = {}
    get = lambda k: form.get(k, "").strip()  # noqa: E731

    if not get("full_name"):
        errors["full_name"] = "Full name is required"

    email = get("email")
    if not email:
        errors["email"] = "Email is required"
    elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors["email"] = "Email is not a valid email address"
    elif email.lower() in existing_emails:
        errors["email"] = "A client with this email address is already registered"

    digits = re.sub(r"\D", "", get("phone"))
    if not get("phone"):
        errors["phone"] = "Phone is required"
    elif len(digits) != 10 or not digits.startswith("0"):
        errors["phone"] = "Phone must be a 10 digit Australian number starting with 0"

    if not get("suburb"):
        errors["suburb"] = "Suburb is required"

    state = get("state")
    if state not in STATE_RANGES:
        errors["state"] = "State is required"

    postcode = get("postcode")
    if not re.fullmatch(r"\d{4}", postcode):
        errors["postcode"] = "Postcode must be 4 digits"
    elif state in STATE_RANGES and not any(lo <= int(postcode) <= hi for lo, hi in STATE_RANGES[state]):
        errors["postcode"] = f"Postcode {postcode} is not valid for {state}"

    if get("service") not in SERVICES:
        errors["service"] = "Service is required"

    try:
        start = date.fromisoformat(get("start_date"))
        if start.weekday() >= 5:
            errors["start_date"] = "Onsite visits are Monday to Friday only"
    except ValueError:
        errors["start_date"] = "Start date must be a valid date"
    return errors


# ---------- HTML ----------
PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
 body{{font-family:Inter,Segoe UI,Arial,sans-serif;background:#f8fafc;color:#1e293b;margin:0}}
 header{{background:#102a43;color:#fff;padding:14px 28px;display:flex;justify-content:space-between;align-items:center}}
 header b{{letter-spacing:.04em}} header a{{color:#67e8f9;text-decoration:none;font-size:14px}}
 main{{max-width:760px;margin:24px auto;padding:0 16px}}
 .card{{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:26px;box-shadow:0 8px 24px -14px rgba(2,132,199,.35)}}
 .demo{{background:#fffbeb;border:1px solid #fde68a;color:#92400e;border-radius:10px;padding:8px 12px;font-size:13px;margin-bottom:16px}}
 h1{{font-size:22px;margin:0 0 4px}} p.sub{{color:#64748b;margin:0 0 18px;font-size:14px}}
 .grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px 18px}} .full{{grid-column:1/-1}}
 label{{display:block;font-size:13px;font-weight:600;margin-bottom:4px}}
 input[type=text],input[type=email],input[type=date],select,textarea{{width:100%;box-sizing:border-box;padding:9px 10px;border:1px solid #cbd5e1;border-radius:8px;font:inherit;background:#fff}}
 .bad input,.bad select{{border-color:#dc2626;background:#fef2f2}}
 .field-error{{color:#b91c1c;font-size:13px;margin:4px 0 0}}
 button{{background:#0284c7;color:#fff;border:0;border-radius:10px;padding:11px 22px;font-weight:700;font-size:15px;cursor:pointer;margin-top:6px}}
 table{{width:100%;border-collapse:collapse;font-size:13px}} th,td{{text-align:left;padding:8px;border-bottom:1px solid #e2e8f0}}
 #confirmation{{background:#ecfdf5;border:1px solid #6ee7b7;border-radius:12px;padding:22px}}
 #confirmation h2{{margin:0 0 6px;color:#047857}}
 @media(max-width:640px){{.grid{{grid-template-columns:1fr}}}}
</style></head><body>
<header><b>HARBOUR LIGHT SERVICES</b><a href="/admin">View registrations</a></header>
<main><div class="demo">Demo portal for a portfolio project. Not a real service. Data is stored in a local file.</div>
<div class="card">{body}</div></main></body></html>"""


def _field(name: str, label: str, inner: str, errors: dict[str, str], full: bool = False) -> str:
    cls = ("full " if full else "") + ("bad" if name in errors else "")
    err = f'<p class="field-error" data-field="{name}">{html.escape(errors[name])}</p>' if name in errors else ""
    return f'<div class="{cls.strip()}"><label for="{name}">{html.escape(label)}</label>{inner}{err}</div>'


def render_form(values: dict[str, str] | None = None, errors: dict[str, str] | None = None) -> str:
    v, errors = values or {}, errors or {}
    val = lambda k: html.escape(v.get(k, ""), quote=True)  # noqa: E731

    def text(name: str, kind: str = "text") -> str:
        return f'<input type="{kind}" id="{name}" name="{name}" value="{val(name)}">'

    def select(name: str, options: list[str]) -> str:
        opts = '<option value="">Select...</option>' + "".join(
            f'<option value="{html.escape(o)}"{" selected" if v.get(name) == o else ""}>{html.escape(o)}</option>'
            for o in options
        )
        return f'<select id="{name}" name="{name}">{opts}</select>'

    checked = " checked" if v.get("consent") else ""
    body = f"""<h1>Client registration</h1><p class="sub">Register a new client for onsite services.</p>
<form method="post" action="/register" novalidate><div class="grid">
{_field("full_name", "Full name", text("full_name"), errors)}
{_field("email", "Email", text("email", "email"), errors)}
{_field("phone", "Phone", text("phone"), errors)}
{_field("company", "Company (optional)", text("company"), errors)}
{_field("suburb", "Suburb", text("suburb"), errors)}
{_field("state", "State", select("state", list(STATE_RANGES)), errors)}
{_field("postcode", "Postcode", text("postcode"), errors)}
{_field("service", "Service", select("service", SERVICES), errors)}
{_field("start_date", "Preferred start date", text("start_date", "date"), errors)}
<div><label>&nbsp;</label><label><input type="checkbox" id="consent" name="consent" value="yes"{checked}> Send me updates</label></div>
{_field("notes", "Notes (optional)", f'<textarea id="notes" name="notes" rows="3">{val("notes")}</textarea>', errors, full=True)}
</div><button type="submit" id="submit">Register client</button></form>"""
    return PAGE.format(title="Client registration", body=body)


def render_confirmation(reference: str) -> str:
    body = (f'<div id="confirmation"><h2>Registration received</h2>'
            f'<p>Your reference is <strong id="reference">{html.escape(reference)}</strong></p>'
            f'<p><a href="/register">Register another client</a></p></div>')
    return PAGE.format(title="Registration received", body=body)


def render_admin(records: list[dict]) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(r['reference'])}</td><td>{html.escape(r['full_name'])}</td>"
        f"<td>{html.escape(r['email'])}</td><td>{html.escape(r.get('company', ''))}</td>"
        f"<td>{html.escape(r['suburb'])} {html.escape(r['state'])} {html.escape(r['postcode'])}</td>"
        f"<td>{html.escape(r['service'])}</td><td>{html.escape(r['start_date'])}</td></tr>"
        for r in records
    ) or '<tr><td colspan="7">No registrations yet.</td></tr>'
    body = (f"<h1>Registrations ({len(records)})</h1><table><tr><th>Ref</th><th>Name</th><th>Email</th>"
            f"<th>Company</th><th>Location</th><th>Service</th><th>Start</th></tr>{rows}</table>")
    return PAGE.format(title="Registrations", body=body)


class PortalHandler(BaseHTTPRequestHandler):
    store: Store

    def log_message(self, *args) -> None:  # keep the console quiet
        pass

    def _send(self, body: str, status: int = 200) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/", "/register"):
            self._send(render_form())
        elif path == "/admin":
            self._send(render_admin(self.store.all()))
        elif path == "/health":
            self._send("ok")
        else:
            self._send(PAGE.format(title="Not found", body="<h1>Page not found</h1>"), 404)

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/register":
            self._send("Not found", 404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        parsed = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True)
        form = {k: v[0] for k, v in parsed.items()}
        existing = {r["email"].lower() for r in self.store.all()}
        errors = validate(form, existing)
        if errors:
            self._send(render_form(form, errors), 422)
            return
        record = {k: form.get(k, "").strip() for k in
                  ("full_name", "email", "phone", "company", "suburb", "state",
                   "postcode", "service", "start_date", "notes")}
        record["consent"] = "yes" if form.get("consent") else "no"
        self._send(render_confirmation(self.store.add(record)))


def make_server(host: str = "127.0.0.1", port: int = 8000, data_path: Path | str = DEFAULT_DATA) -> ThreadingHTTPServer:
    store = Store(Path(data_path))
    handler = type("BoundHandler", (PortalHandler,), {"store": store})
    server = ThreadingHTTPServer((host, port), handler)
    server.store = store  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the demo client registration portal")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="JSON file used as the database")
    parser.add_argument("--reset", action="store_true", help="Delete existing registrations first")
    args = parser.parse_args(argv)
    server = make_server("127.0.0.1", args.port, args.data)
    if args.reset:
        server.store.reset()  # type: ignore[attr-defined]
    print(f"Demo portal running at http://127.0.0.1:{args.port}/register  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
