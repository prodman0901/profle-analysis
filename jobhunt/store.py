"""Tabs in a Google Sheet when credentials exist, else CSV files in out/ (git-ignored)."""
import csv
import json
import os
from pathlib import Path

ROLES_COLS = ["found_at_utc", "source", "role", "company", "author", "location", "experience", "fit_score",
              "verified_status", "posted_text", "contact", "apply_url", "status", "jd"]
LINKS_COLS = ["url", "added_at", "check_status"]
SENT_COLS = ["queued_at", "apply_url", "role", "company", "to_email", "subject", "body", "approved", "status",
             "sent_at", "followups_sent", "last_followup_at", "message_id", "jd", "checkins_sent"]
SUPPRESS_COLS = ["email", "reason", "added_at"]
RUNLOG_COLS = ["run_at_utc", "kind", "details"]
REPLYLOG_COLS = ["message_id", "from_addr", "intent", "action", "at"]
PENDING_COLS = ["created_at", "to_email", "role", "intent", "sensitive", "their_message", "status", "your_answer"]
DRAFTS_COLS = ["created_at", "to_email", "subject", "body", "status"]

_sheet = None


def _spreadsheet():
    global _sheet
    if _sheet is not None:
        return _sheet or None
    sid, sa = os.getenv("GOOGLE_SHEET_ID"), os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not (sid and sa):
        _sheet = False
        return None
    import gspread
    from google.oauth2.service_account import Credentials
    creds = Credentials.from_service_account_info(json.loads(sa), scopes=["https://www.googleapis.com/auth/spreadsheets"])
    _sheet = gspread.authorize(creds).open_by_key(sid)
    return _sheet


class Tab:
    def __init__(self, name, columns):
        self.name, self.columns = name, columns

    # -- reading
    def rows(self):
        sh = _spreadsheet()
        if sh:
            try:
                ws = sh.worksheet(self.name)
            except Exception:
                return []
            return ws.get_all_records(expected_headers=[])
        p = Path("out") / f"{self.name}.csv"
        if not p.exists():
            return []
        with p.open() as f:
            return list(csv.DictReader(f))

    # -- writing
    def save_all(self, rows):
        sh = _spreadsheet()
        data = [self.columns] + [[r.get(c, "") for c in self.columns] for r in rows]
        if sh:
            try:
                ws = sh.worksheet(self.name)
            except Exception:
                ws = sh.add_worksheet(self.name, rows=max(2000, len(data) + 100), cols=len(self.columns))
            ws.clear()
            ws.update(values=data, range_name="A1", value_input_option="RAW")
            return
        p = Path("out") / f"{self.name}.csv"
        p.parent.mkdir(exist_ok=True)
        with p.open("w", newline="") as f:
            csv.writer(f).writerows(data)

    def append(self, new_rows, key=None):
        """Append rows, skipping any whose `key` value already exists. Returns count added."""
        cur = self.rows()
        if key:
            seen = {str(r.get(key, "")) for r in cur}
            new_rows = [r for r in new_rows if str(r.get(key, "")) not in seen]
        if not new_rows:
            return 0
        self.save_all(cur + new_rows)
        return len(new_rows)


ROLES = Tab("roles", ROLES_COLS)
LINKS = Tab("links", LINKS_COLS)
SENT = Tab("sent_log", SENT_COLS)
SUPPRESS = Tab("suppression", SUPPRESS_COLS)
RUNLOG = Tab("run_log", RUNLOG_COLS)
REPLYLOG = Tab("reply_log", REPLYLOG_COLS)
PENDING = Tab("pending_questions", PENDING_COLS)
DRAFTS = Tab("reply_drafts", DRAFTS_COLS)


def write(rows):
    where = "sheet" if _spreadsheet() else "csv"
    return ROLES.append(rows, key="apply_url"), where
