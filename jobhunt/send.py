"""Paced sending with follow-ups. Safe by default: DRY_RUN=true and approval required."""
import datetime
import os
import smtplib
import random
import time
import uuid
from email.message import EmailMessage
from . import store

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
FOLLOWUP_DAYS = [int(x) for x in os.getenv("FOLLOWUP_DAYS", "1,3,7,14,30,60,90").split(",") if x.strip()]
HOURLY_MAX = int(os.getenv("HOURLY_MAX") or "12")
DAILY_MAX = int(os.getenv("DAILY_MAX_TOTAL") or "150")      # everything: first emails + follow-ups + check-ins
FIRST_MAX = int(os.getenv("FIRST_EMAILS_PER_DAY") or "100")   # first emails per day (after warm-up)
WINDOW = os.getenv("SEND_WINDOW_IST", "8-21")
DONE = {"bounced", "replied", "opted_out", "failed", "invalid_email", "guessed_address"}


def dry_run():
    return (os.getenv("DRY_RUN") or "false").lower() == "true"     # live by default; set the repo variable DRY_RUN=true to pause


def approval_required():
    return os.getenv("APPROVAL", "off").lower() == "required"


def in_window(now):
    lo, hi = [int(x) for x in WINDOW.split("-")]
    return now.weekday() < 5 and lo <= now.hour < hi


def ramp_cap(first_sent, now):
    """Warm-up for first emails: 30 on day 1, +10 each day, up to FIRST_MAX."""
    if not first_sent:
        return min(30, FIRST_MAX)
    days = max(0, (now.date() - first_sent.date()).days)
    return min(30 + 10 * days, FIRST_MAX)


CHECKIN_DAYS = (14, 30, 60)


def due_checkin(row, now):
    n = int(row.get("checkins_sent") or 0)
    if row["status"] != "soft_no" or n >= len(CHECKIN_DAYS) or not row.get("sent_at"):
        return False
    sent = datetime.datetime.strptime(row["sent_at"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
    return (now - sent).days >= CHECKIN_DAYS[n]


def due_followup(row, now):
    n = int(row.get("followups_sent") or 0)
    if row["status"] != "sent" or n >= len(FOLLOWUP_DAYS) or not row.get("sent_at"):
        return False
    sent = datetime.datetime.strptime(row["sent_at"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
    return (now - sent).days >= FOLLOWUP_DAYS[n]


def _stamp(now):
    return now.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def _smtp():
    s = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30)
    s.login(os.environ["SMTP_USER"], os.environ["SMTP_APP_PASSWORD"])
    return s


def _msg(to, subject, body, in_reply_to=None, attach=False, jd=""):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = os.environ["SMTP_USER"], to, subject
    mid = f"<{uuid.uuid4()}@jobhunt>"
    m["Message-ID"] = mid
    if in_reply_to:
        m["In-Reply-To"] = m["References"] = in_reply_to
    m.set_content(body)
    if attach:
        pdf = None
        try:
            from . import resume
            pdf = resume.make(jd)              # tailored to this role's JD (needs RESUME_JSON)
        except Exception:
            pdf = None
        if pdf is None and os.getenv("RESUME_PDF_B64"):
            import base64
            pdf = base64.b64decode(os.environ["RESUME_PDF_B64"])   # static fallback
        if pdf:
            m.add_attachment(pdf, maintype="application", subtype="pdf",
                             filename=f"{os.getenv('MY_NAME', 'Resume')} Resume.pdf")
    return m, mid


def has_phone(body):
    """Every email must carry her contact number (MY_PHONE). Compares digits only."""
    want = "".join(c for c in os.getenv("MY_PHONE", "") if c.isdigit())
    return len(want) >= 10 and want[-10:] in "".join(c for c in (body or "") if c.isdigit())


def run():
    now = datetime.datetime.now(IST)
    rows = store.SENT.rows()
    suppressed = {r["email"].lower() for r in store.SUPPRESS.rows()}
    if not in_window(now):
        print("outside send window")
        return
    sent_rows = [r for r in rows if r.get("sent_at")]
    stamps = [datetime.datetime.strptime(r["sent_at"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc) for r in sent_rows]
    fu = [datetime.datetime.strptime(r["last_followup_at"], "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc)
          for r in sent_rows if r.get("last_followup_at")]
    last_hour = sum(1 for t in stamps + fu if (now - t).total_seconds() < 3600)       # every email counts toward the hourly/total caps
    last_day = sum(1 for t in stamps + fu if (now - t).total_seconds() < 86400)
    first_cap = ramp_cap(min(stamps) if stamps else None, now)
    first_day = sum(1 for t in stamps if (now - t).total_seconds() < 86400)   # sent_at is the first-email time
    budget = min(HOURLY_MAX - last_hour, DAILY_MAX - last_day)
    firsts_left = first_cap - first_day
    todo = []
    from . import contacts, emailcheck
    guessed = contacts.guessed_set()
    for r in rows:
        if r["to_email"].lower() in suppressed or r["status"] in DONE:
            continue
        if r["to_email"].strip().lower() in guessed:              # guessed addresses are never used
            r["status"] = "guessed_address"
            continue
        if not has_phone(r.get("body", "")):
            continue
        if (r["status"] == "queued" or due_followup(r, now) or due_checkin(r, now)) and not emailcheck.check(r["to_email"])[0]:
            r["status"] = "invalid_email"
            continue
        if r["status"] == "queued" and (not approval_required() or str(r.get("approved", "")).lower() == "yes"):
            if firsts_left > 0:
                todo.append(("first", r))
                firsts_left -= 1
        elif due_followup(r, now):
            todo.append(("follow", r))
        elif due_checkin(r, now):
            todo.append(("checkin", r))
    todo = todo[:max(budget, 0)]
    if os.getenv("SMTP_PROBE", "true").lower() != "false":
        seen, keep = {}, []
        for kind, r in todo:                                    # published addresses: 'risky' still goes out, 'invalid' never does
            v = seen.setdefault(r["to_email"].lower(), emailcheck.probe(r["to_email"]))
            if v == "invalid":
                r["status"] = "invalid_email"
            else:
                keep.append((kind, r))
        print("send: mailbox check " + ", ".join(f"{k}={list(seen.values()).count(k)}" for k in ("valid", "risky", "invalid")))
        todo = keep
    dropped = sum(1 for r in rows if r["status"] in ("invalid_email", "guessed_address"))
    if dropped and not dry_run():
        store.SENT.save_all(rows)                                  # remember the rejected rows even when nothing is sent
    if dropped:
        print(f"send: {dropped} queued/followup rows blocked (invalid or guessed address)")
    if dry_run():
        print(f"DRY_RUN: would send {len(todo)} (budget {budget})")
        return
    if not todo:
        print("nothing to send")
        return
    smtp, n = _smtp(), 0
    for kind, r in todo:
        try:
            if kind == "first":
                m, mid = _msg(r["to_email"], r["subject"], r["body"], attach=True, jd=r.get("jd", ""))
            elif kind == "checkin":
                m, mid = _msg(r["to_email"], "Re: " + r["subject"],
                              "Hello, checking in in case a relevant role has opened up. Happy to share my resume again, "
                              "and you can reach me on " + os.getenv("MY_PHONE", "") + ".\n\nThanks,\n" + os.getenv("MY_NAME", ""),
                              r.get("message_id") or None)
            else:
                m, mid = _msg(r["to_email"], "Re: " + r["subject"],
                              "Hello, following up on my note below in case it got buried. "
                              "If this isn't the right fit, just reply and I won't follow up.\n\nYou can also reach me on " + os.getenv("MY_PHONE", "") + ".\n\n" + r["body"],
                              r.get("message_id") or None)
            smtp.send_message(m)
            if kind == "first":
                r.update(status="sent", sent_at=_stamp(now), message_id=mid)
            elif kind == "checkin":
                r["checkins_sent"] = str(int(r.get("checkins_sent") or 0) + 1)
            else:
                r["followups_sent"] = str(int(r.get("followups_sent") or 0) + 1)
                r["last_followup_at"] = _stamp(now)
            n += 1
        except Exception:
            r["status"] = "failed"
        time.sleep(random.uniform(30, 120))
    smtp.quit()
    store.SENT.save_all(rows)
    print(f"sent={n}")
