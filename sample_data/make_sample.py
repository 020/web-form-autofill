"""Build sample_data/clients.xlsx. Every record is synthetic.

Names are invented, emails use the reserved example.com domain, and phone numbers
sit in the ranges Australia reserves for fiction. Five rows are broken on purpose,
each in a different way, so the demo shows how failures are caught and flagged.
"""
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADERS = ["Full Name", "Email", "Phone", "Company", "Suburb", "State", "Postcode",
           "Service", "Start Date", "Updates", "Notes"]

# (Full Name, Email, Phone, Company, Suburb, State, Postcode, Service, Start Date, Updates, Notes)
ROWS = [
    ("Ava Thornton", "ava.thornton@example.com", "08 5550 0101", "Thornton Bakehouse", "Fremantle", "WA", 6160, "Process Audit", date(2027, 2, 1), "Yes", "Weekly stock sheet takes 3 hours"),
    ("Ben Okafor", "ben.okafor@example.com", "0491 570 156", "Okafor Earthworks", "Joondalup", "WA", 6027, "Automation Pilot", date(2027, 2, 2), "No", None),
    ("Chloe Marsh", "chloe.marsh@example.com", "08 5550 0103", "Marsh Conveyancing", "Subiaco", "WA", 6008, "Dashboard Build", date(2027, 2, 3), "Yes", None),
    ("Dmitri Volkov", "dmitri.volkov@example.com", "08 5550 0104", "Volkov Roofing", "Scarborough", "WA", 6019, "Process Audit", date(2027, 2, 4), "No", "Quotes are re-typed from email"),
    # 6: broken email, caught by our own checks before the browser opens
    ("Eleni Papas", "eleni.papas.example.com", "08 5550 0105", "Papas Plumbing", "Claremont", "WA", 6010, "Automation Pilot", date(2027, 2, 5), "Yes", None),
    ("Grace Liu", "grace.liu@example.com", "07 5550 0107", "Liu Plumbing", "Brisbane", "QLD", 4000, "Automation Pilot", "08/02/2027", "No", "Date typed as text, DD/MM/YYYY"),
    ("Hamish Reid", "hamish.reid@example.com", "03 5550 0108", "Reid Mowing", "Melbourne", "VIC", 3000, "Process Audit", date(2027, 2, 9), "Yes", None),
    # 10: same email as row 3, only the portal knows it is a duplicate
    ("Isla Brennan", "ben.okafor@example.com", "0491 570 158", "Brennan Waste", "Perth", "WA", 6000, "Dashboard Build", date(2027, 2, 9), "No", None),
    # 12: postcode belongs to Victoria, state says WA
    ("Kiri Walker", "kiri.walker@example.com", "08 5550 0111", "Walker Tiling", "Perth", "WA", 3000, "Process Audit", date(2027, 2, 10), "Yes", None),
    # 13: start date is a Saturday
    ("Liam Foster", "liam.foster@example.com", "08 5550 0112", "Foster Fencing", "Adelaide", "SA", 5000, "Process Audit", date(2027, 2, 6), "No", None),
    ("Maya Singh", "maya.singh@example.com", "02 5550 0113", "Singh Accounting", "Sydney", "NSW", 2000, "Forecasting", date(2027, 2, 11), "Yes", None),
    # 15: name left blank
    (None, "noah.price@example.com", "03 5550 0114", "Price Pavers", "Hobart", "TAS", 7000, "Automation Pilot", date(2027, 2, 12), "No", None),
    # 16: postcode stored as the number 800, the script restores the leading zero
    ("Olivia Grant", "olivia.grant@example.com", "08 5550 0115", "Grant Landscapes", "Darwin", "NT", 800, "Process Audit", date(2027, 2, 15), "Yes", "Postcode 0800 loses its zero in Excel"),
]

NOTES = [
    ("What this file is", "Synthetic sample data for the form-entry demo. No real people or businesses."),
    ("How to use it", "Run the demo portal, then run the script against the 'Clients' sheet. One row = one form submission."),
    ("Row 6", "Email has no @. Caught by the script's own checks, nothing is sent."),
    ("Row 10", "Email already used in row 3. Only the portal can tell, so the portal rejects it."),
    ("Row 12", "Postcode 3000 is Victorian but State says WA. The portal rejects it."),
    ("Row 13", "Start date is a Saturday. The portal only books weekdays."),
    ("Row 15", "Full Name is blank. Caught by the script's own checks."),
    ("Row 16", "Postcode was stored as the number 800. The script restores the leading zero (0800)."),
    ("Row 8", "Start date typed as text (08/02/2027). The script reads it correctly."),
    ("Expected result", "10 rows submitted and 5 flagged when run with --on-error continue."),
]


def build(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Clients"
    base = Font(name="Arial", size=10)
    ws.append(HEADERS)
    for c in ws[1]:
        c.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="102A43")
        c.alignment = Alignment(vertical="center")
    for row in ROWS:
        ws.append(list(row))
    for r in ws.iter_rows(min_row=2):
        for c in r:
            c.font = base
        r[8].number_format = "yyyy-mm-dd"   # Start Date
    for i, w in enumerate([18, 28, 16, 22, 14, 8, 10, 18, 13, 9, 34], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"

    notes = wb.create_sheet("Notes")
    notes.append(["Topic", "Detail"])
    for c in notes[1]:
        c.font = Font(name="Arial", size=10, bold=True)
    for topic, detail in NOTES:
        notes.append([topic, detail])
    for r in notes.iter_rows(min_row=2):
        for c in r:
            c.font = base
            c.alignment = Alignment(wrap_text=True, vertical="top")
    notes.column_dimensions["A"].width = 18
    notes.column_dimensions["B"].width = 90
    wb.save(path)


if __name__ == "__main__":
    out = Path(__file__).parent / "clients.xlsx"
    build(out)
    print(f"Wrote {out}")
