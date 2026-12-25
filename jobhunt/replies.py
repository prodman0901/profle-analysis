"""Reply engine (lean port of ResearchL's): read replies to OUR outreach, classify, decide, answer.

Privacy (public repo, public logs): message text, subjects and addresses are never printed; only counts.
Only mail from an address we wrote to has its body read.
Policy: opt-outs stop everything; polite 'no' pauses to check-ins; routine intents (ack, resend resume, confirm interest)
get a short factual reply; anything touching pay, notice, offers, documents, legal or scheduling goes to the
`pending_questions` tab for her to answer. No model is used: intents come from rules, replies from fixed templates."""
import datetime
import email
import imaplib
import os
import re
from email.header import decode_header, make_header
from email.utils import getaddresses
from . import store, send

AUTO_OK = set((os.getenv("REPLY_AUTO_OK") or "ack,send_resume_again,confirm_interest").split(","))
CHECKIN_DAYS = (14, 30, 60)

SENSITIVE = {
    "salary": r"\bsalary\b|\bctc\b|\bcompensation\b|expected (pay|package|salary)|current (pay|package)|\blpa\b|\bpackage\b|\bremuneration\b",
    "notice_period": r"notice period|when can you join|how soon can you join|last working day|serving notice|joining (date|time)",
    "availability": r"\bavailab(le|ility)\b|\bslot\b|\bcalendar\b|what time|which (day|date)|\bschedule\b|\breschedule\b|\bzoom\b|google meet|teams link|(call|interview|meeting) (on|at|tomorrow|today)",
    "offer": r"\boffer\b|\bnegotiat|\bcounter\b|\bhike\b|\bbonus\b",
    "documents": r"\baadhaar\b|\bpan card\b|\bpassport\b|id proof|payslip|salary slip|relieving|experience letter|marksheet|certificates?\b|date of birth|address proof|bank (details|account)",
    "background_check": r"background (check|verification)|\bbgv\b|reference check",
    "legal": r"\bnda\b|\bcontract\b|\bagreement\b|legal|non[- ]compete|\bbond\b",
}
SENS = {k: re.compile(v, re.I) for k, v in SENSITIVE.items()}
NOREPLY = re.compile(r"mailer-daemon|postmaster|no-?reply|do-?not-?reply|donotreply|bounce|notifications?@|automated@", re.I)
OOO = re.compile(r"out of (the )?office|automatic reply|auto[- ]?reply|autoreply|vacation|away from (the )?office|on leave|will be back|returning on", re.I)
OPT_OUT = re.compile(r"unsubscribe|remove (me|my (e-?mail|address|details|name))|take me off|stop (e-?mailing|writing|contacting|sending|messaging)|do not (contact|e-?mail|write|message|call)"
                     r"|don'?t (contact|e-?mail|write|message)|no more (e-?mails|messages)|opt[- ]?out|\bspam\b|harass|legal action|\blawyer|\bgdpr\b|leave me alone|how did you get my", re.I)
SOFT_NO = re.compile(r"\bno (current |open |suitable |relevant )?(openings?|vacanc(y|ies)|roles?|positions?|requirements?)\b|not (currently |actively )?(hiring|recruiting)|hiring freeze|on hold"
                     r"|(position|role|vacancy) (has been |is |was )?(filled|closed|no longer (open|available))|not (a |the )?(good |right )?fit|(keep|retain|hold|save) (your|the) (cv|resume|profile)"
                     r"|on file|no longer (hiring|looking)|(moving|proceeding) forward with (another|other)|will (reach|get back|contact) (out )?(to you )?(if|when|once)", re.I)
RESEND = re.compile(r"(send|share|attach|forward|resend) (me )?(your |the |an? )?(updated |latest |current |detailed )?(cv|resume|profile)|(cv|resume) (is )?(not|wasn'?t) attached|(didn'?t|did not|haven'?t) (receive|get|see) (your |the )?(cv|resume|attachment)", re.I)
INTEREST = re.compile(r"(are|were) you (still )?(interested|looking|open)|interested in (this|the|our) (role|opportunity|position)|would you be interested|(still )?open to (this|the) (role|opportunity)", re.I)
ACK = re.compile(r"\b(thanks|thank you|received|noted|will (review|check|revert|get back)|shared with|forwarded|looking into|go(ing)? through)\b", re.I)


def clean_body(text):
    """Drop quoted history and signatures so rules only see what the person wrote."""
    out = []
    for ln in (text or "").splitlines():
        if ln.startswith(">") or re.match(r"^On .{5,120} wrote:\s*$", ln) or ln.strip().lower().startswith("from:") and out:
            break
        out.append(ln)
    return "\n".join(out)[:3000]


def sensitive_tags(text):
    return sorted(k for k, rx in SENS.items() if rx.search(text or ""))


def classify(sender, subject, body):
    """-> (intent, tags). Order matters: stop requests first, then sensitive topics, then everything else."""
    text = clean_body(body)
    blob = f"{subject or ''}\n{text}"
    if NOREPLY.search(sender or "") or OOO.search(subject or "") or OOO.search(text[:400]):
        return "auto_reply", []
    if OPT_OUT.search(blob):
        return "opt_out", []
    tags = sensitive_tags(blob)
    if SOFT_NO.search(blob):
        return "no_roles_now", tags
    if tags:
        return ("offer_or_negotiation" if "offer" in tags else "schedule_call" if "availability" in tags else "asks_question"), tags
    if RESEND.search(blob):
        return "send_resume_again", tags
    if INTEREST.search(blob):
        return "confirm_interest", tags
    if "?" in text or re.search(r"\bplease (share|confirm|provide|let me know)\b", text, re.I):
        return "asks_question", tags
    if ACK.search(text) and len(text) < 600:
        return "ack", tags
    return "other", tags


def decide(intent, tags, mode):
    """-> action: stop | checkin | ignore | reply | draft | escalate"""
    if intent == "opt_out":
        return "stop"
    if intent == "no_roles_now":
        return "checkin"
    if intent == "auto_reply":
        return "ignore"
    if tags or intent not in AUTO_OK:
        return "escalate"
    return "reply" if mode == "send" else "draft"


def reply_text(intent, first, role, phone, name):
    hi = f"Hi {first}," if first else "Hello,"
    role_txt = f" the {role} role" if role else " the role"
    if intent == "send_resume_again":
        body = f"{hi}\n\nMy resume is attached again. I'm keen on{role_txt} and happy to speak whenever suits you. You can reach me on {phone}."
    elif intent == "confirm_interest":
        body = f"{hi}\n\nYes, I'm very interested in{role_txt} and available to speak. You can reach me on {phone}."
    else:
        body = f"{hi}\n\nThank you. I'm keen to be considered for{role_txt} and happy to speak whenever suits you. You can reach me on {phone}."
    return body + f"\n\nThanks,\n{name}\n{phone}\n"


def _hdr(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def _text(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                return (part.get_payload(decode=True) or b"").decode(errors="ignore")
        return ""
    return (msg.get_payload(decode=True) or b"").decode(errors="ignore")


def run(days=4):
    user, pw = os.getenv("SMTP_USER"), os.getenv("SMTP_APP_PASSWORD")
    if not (user and pw):
        print("replies: no mailbox configured")
        return
    mode = "draft" if send.dry_run() else (os.getenv("REPLY_MODE") or "send").lower()
    rows = store.SENT.rows()
    by_addr = {r["to_email"].lower(): r for r in rows}
    seen = {r["message_id"] for r in store.REPLYLOG.rows()}
    name, phone = os.getenv("MY_NAME", ""), os.getenv("MY_PHONE", "")
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(user, pw)
    imap.select("INBOX")
    since = (datetime.date.today() - datetime.timedelta(days=days)).strftime("%d-%b-%Y")
    _, ids = imap.search(None, f'(SINCE "{since}")')
    stats = {"seen": 0, "stop": 0, "checkin": 0, "ignore": 0, "reply": 0, "draft": 0, "escalate": 0}
    logs, pend, drafts, out_msgs = [], [], [], []
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    for i in ids[0].split():
        _, hd = imap.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM MESSAGE-ID)])")
        h = email.message_from_bytes(hd[0][1])
        sender = (getaddresses([h.get("From", "")])[0][1] or "").lower()
        mid = (h.get("Message-ID") or "").strip()
        if sender not in by_addr or mid in seen:
            continue                                   # only people we wrote to; each message handled once
        _, data = imap.fetch(i, "(RFC822)")
        msg = email.message_from_bytes(data[0][1])
        subject, body = _hdr(msg.get("Subject")), _text(msg)
        intent, tags = classify(msg.get("From", ""), subject, body)
        action = decide(intent, tags, mode)
        row = by_addr[sender]
        stats["seen"] += 1
        stats[action] += 1
        first = (re.sub(r"[^A-Za-z ]", " ", (getaddresses([h.get("From", "")])[0][0] or "")).split() or [""])[0].capitalize()
        if action == "stop":
            row["status"] = "opted_out"
            store.SUPPRESS.append([{"email": sender, "reason": "opt_out reply", "added_at": now}], key="email")
        elif action == "checkin":
            row["status"] = "soft_no"
        elif action in ("reply", "draft"):
            row["status"] = "replied"
            text = reply_text(intent, first, row.get("role", ""), phone, name)
            if action == "reply" and name and phone:
                m, newid = send._msg(sender, "Re: " + subject, text, in_reply_to=mid, attach=(intent == "send_resume_again"), jd=row.get("jd", ""))
                out_msgs.append(m)
            else:
                drafts.append({"created_at": now, "to_email": sender, "subject": "Re: " + subject, "body": text, "status": "to send"})
        elif action == "escalate":
            row["status"] = "replied"
            pend.append({"created_at": now, "to_email": sender, "role": row.get("role", ""), "intent": intent,
                         "sensitive": ",".join(tags), "their_message": clean_body(body)[:700], "status": "needs you", "your_answer": ""})
        logs.append({"message_id": mid, "from_addr": sender, "intent": intent, "action": action, "at": now})
    imap.logout()
    if out_msgs:
        import smtplib
        s = send._smtp()
        for m in out_msgs:
            s.send_message(m)
        s.quit()
    store.SENT.save_all(rows)
    store.REPLYLOG.append(logs)
    store.PENDING.append(pend)
    store.DRAFTS.append(drafts)
    print("replies: " + " ".join(f"{k}={v}" for k, v in stats.items()))
