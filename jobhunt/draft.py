"""Build email drafts from the private profile. Template-based, free, fact-guarded."""
import datetime
import os
from . import profile, store

MIN_SCORE = int(os.getenv("DRAFT_MIN_SCORE", "55"))
OPT_OUT = "If this isn't the right fit, just reply and I won't follow up."


def build(job, prof):
    name = os.getenv("MY_NAME", "")
    phone = os.getenv("MY_PHONE", "")
    link = os.getenv("MY_LINKEDIN", "")
    bullets = profile.pick(prof, f"{job['role']} {job.get('company','')}")
    if not (name and bullets):
        return None
    body = (f"Hello,\n\nI'm writing about the {job['role']} role"
            f"{' at ' + job['company'] if job.get('company') else ''}. "
            f"A few points that match what you're looking for:\n\n"
            + "\n".join(f"- {b}" for b in bullets)
            + f"\n\nI'm based in Nagpur and open to the travel this role needs. "
              f"My details: {phone} {link}\n\nWarm regards,\n{name}\n\n{OPT_OUT}\n")
    if not profile.numbers_ok(body, prof + " " + phone + " " + link):
        return None
    return {"subject": f"{job['role']} - application from {name}", "body": body}


def queue(roles_rows):
    prof = profile.load()
    suppressed = {r["email"].lower() for r in store.SUPPRESS.rows()}
    sent = {r["to_email"].lower() for r in store.SENT.rows()}
    new = []
    for r in roles_rows:
        c = (r.get("contact") or "").split(";")[0].strip().lower()
        if not c or c in suppressed or c in sent:
            continue
        if r.get("verified_status") not in ("open", "unknown") or int(r.get("fit_score") or 0) < MIN_SCORE:
            continue
        d = build({"role": r["role"], "company": r.get("company", "")}, prof)
        if not d:
            continue
        new.append({"queued_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "apply_url": r["apply_url"],
                    "role": r["role"], "company": r.get("company", ""), "to_email": c, "subject": d["subject"],
                    "body": d["body"], "approved": "", "status": "queued", "sent_at": "", "followups_sent": "0",
                    "last_followup_at": "", "message_id": ""})
        sent.add(c)
    return store.SENT.append(new, key="to_email")
