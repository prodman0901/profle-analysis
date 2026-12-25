"""Scan the mailbox for bounces, replies and opt-outs. Stops follow-ups for those addresses."""
import datetime
import email
import imaplib
import os
import re
from . import store

OPT_WORDS = ["unsubscribe", "remove me", "do not contact", "don't contact", "stop emailing", "not interested", "no longer interested"]
ADDR = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def classify(sender, subject, body, known):
    """known: set of recipient addresses (lowercase). Returns (address, status) or None."""
    s, sub, b = (sender or "").lower(), (subject or "").lower(), (body or "").lower()
    if "mailer-daemon" in s or "postmaster" in s or "delivery status" in sub or "undeliverable" in sub:
        for a in ADDR.findall(body or ""):
            if a.lower() in known:
                return a.lower(), "bounced"
        return None
    m = ADDR.search(s)
    if m and m.group(0) in known:
        if any(w in b or w in sub for w in OPT_WORDS):
            return m.group(0), "opted_out"
        if "out of office" in sub or "automatic reply" in sub:
            return None
        return m.group(0), "replied"
    return None


def _body(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                return part.get_payload(decode=True).decode(errors="ignore")
        return ""
    return (msg.get_payload(decode=True) or b"").decode(errors="ignore")


def run(days=3):
    user, pw = os.getenv("SMTP_USER"), os.getenv("SMTP_APP_PASSWORD")
    if not (user and pw):
        print("inbox: no mailbox configured")
        return
    rows = store.SENT.rows()
    known = {r["to_email"].lower() for r in rows}
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(user, pw)
    imap.select("INBOX")
    since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    _, ids = imap.search(None, f'(SINCE "{since}")')
    changed, supp = 0, []
    for i in ids[0].split():
        _, data = imap.fetch(i, "(RFC822)")
        msg = email.message_from_bytes(data[0][1])
        res = classify(msg.get("From"), msg.get("Subject"), _body(msg), known)
        if not res:
            continue
        addr, status = res
        if status == "replied":
            continue          # intents and replies are handled by replies.py
        for r in rows:
            if r["to_email"].lower() == addr and r["status"] not in ("bounced", "replied", "opted_out"):
                r["status"] = status
                changed += 1
        if status in ("opted_out", "bounced"):
            supp.append({"email": addr, "reason": status, "added_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")})
    imap.logout()
    if changed:
        store.SENT.save_all(rows)
    if supp:
        store.SUPPRESS.append(supp, key="email")
    print(f"inbox: updated={changed}")
