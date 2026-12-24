"""Write to Google Sheet if credentials exist, else to a local CSV (out/, git-ignored)."""
import csv
import json
import os
from pathlib import Path

COLUMNS = ["found_at_utc", "source", "role", "company", "location", "experience", "fit_score",
           "verified_status", "posted_text", "apply_url", "status"]


def _existing_urls_csv(path):
    if not path.exists():
        return set()
    with path.open() as f:
        return {r["apply_url"] for r in csv.DictReader(f)}


def write(rows):
    sid, sa = os.getenv("GOOGLE_SHEET_ID"), os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if sid and sa:
        import gspread
        from google.oauth2.service_account import Credentials
        creds = Credentials.from_service_account_info(
            json.loads(sa), scopes=["https://www.googleapis.com/auth/spreadsheets"])
        sh = gspread.authorize(creds).open_by_key(sid)
        try:
            ws = sh.worksheet("roles")
        except Exception:
            ws = sh.add_worksheet("roles", rows=2000, cols=len(COLUMNS))
            ws.append_row(COLUMNS)
        seen = set(ws.col_values(COLUMNS.index("apply_url") + 1))
        new = [[r.get(c, "") for c in COLUMNS] for r in rows if r["apply_url"] not in seen]
        if new:
            ws.append_rows(new, value_input_option="RAW")
        return len(new), "sheet"
    path = Path("out/roles.csv")
    path.parent.mkdir(exist_ok=True)
    seen = _existing_urls_csv(path)
    new = [r for r in rows if r["apply_url"] not in seen]
    first = not path.exists()
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        if first:
            w.writeheader()
        w.writerows(new)
    return len(new), "csv"
