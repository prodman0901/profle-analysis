"""First emails in the same shape as ResearchL's: a role-specific opening, then 'Why I'm a strong fit' bullets
chosen by what the post asks for. Template-based (no model). Every fact comes from the private PROFILE_MD,
never from this public repo, and any number not in the profile drops the draft."""
import datetime
import os
import re
from . import profile, store

MIN_SCORE = int(os.getenv("DRY_RUN_MIN_SCORE", os.getenv("DRAFT_MIN_SCORE", "55")))
OPT_OUT = "If this isn't the right fit, just reply and I won't follow up."

# (theme, regex on the post, hook phrase for the opening, regex that selects the matching bullet in the profile)
THEMES = [
    ("agency", r"agency|recruit|advisor|\bfc\b|financial consultant|network|posp|onboard|channel", "agency and advisor network building", r"recruit|mentor"),
    ("leadership", r"team|lead|branch|cluster|regional|zonal|target|operations|p&l", "branch and team leadership", r"branch sales operations|promotion"),
    ("sales", r"sales|business development|new business|premium|revenue|client|relationship|hni", "new business and client relationships", r"mdrt|new business premium"),
    ("persistency", r"persistency|retention|renewal|need.?based|productivity|quality", "persistency and need-based selling", r"need-based|persistency"),
    ("channel", r"banca|bank|referral|cross.?sell|partnership|alliance", "channel partnerships and cross-sell", r"bancassurance|referral"),
    ("wealth", r"mutual fund|wealth|invest|ulip|financial planning|distribution", "investment and wealth distribution", r"mutual funds|term, ulip|ulip"),
    ("training", r"training|train\b|capability|mentor|coach|learning|enablement", "training and mentoring field teams", r"mentor|recruit"),
    ("lending", r"loan|nbfc|lending|credit|\blap\b|housing|microfinance", "lending and NBFC business", r"loan"),
]
DEFAULT_ORDER = ["agency", "leadership", "sales"]
KNOWN_ROLES = ["cluster head", "regional sales manager", "regional business head", "regional business manager", "regional manager",
               "zonal sales manager", "zonal head", "zonal manager", "area business manager", "area sales manager", "area manager",
               "branch head", "branch manager", "agency development head", "agency development manager", "channel partnerships manager",
               "distribution head", "sales head", "state head", "circle head", "circle business head", "territory business manager"]
CITY = re.compile(r"nagpur|mumbai|pune|delhi|gurugram|gurgaon|noida|hyderabad|bengaluru|bangalore|chennai|kolkata|ahmedabad|indore|bhopal|raipur|lucknow|jaipur|chandigarh|nashik|aurangabad|amravati|wardha", re.I)


def guess_role(title, text):
    low = f"{title} {text[:600]}".lower()
    for r in sorted(KNOWN_ROLES, key=len, reverse=True):
        if r in low:
            return r.title()
    t = re.sub(r"^(we.?re hiring|we are hiring|hiring|job|jobs|opening|vacancy|now hiring|apply)\b[\s:|!\-]*", "", title or "", flags=re.I).strip(" :-|!")
    return t[:60] if t else ""


def first_name(author):
    a = re.sub(r"\(.*?\)|[^A-Za-z .'-]", " ", author or "").split()
    return a[0].capitalize() if a and len(a[0]) > 1 else ""


def pick_themes(text, k=3):
    t = (text or "").lower()
    scored = sorted(((len(re.findall(rx, t)), -i, name) for i, (name, rx, _h, _b) in enumerate(THEMES)), reverse=True)
    picks = [n for c, _, n in scored if c > 0][:k]
    for n in DEFAULT_ORDER:
        if len(picks) < k and n not in picks:
            picks.append(n)
    return picks


NOTE = re.compile(r"\s*\([^)]*(?:do not|don't|not in resume|internal)[^)]*\)\.?", re.I)


def _bullets(prof):
    """Profile bullets with internal notes such as '(Dates not in resume: do not state them.)' removed."""
    return [NOTE.sub("", b).strip() for s in profile.sections(prof) for b in s["bullets"]]


def crisp(b):
    """One short line: drop parentheticals and everything after the first ';'."""
    b = re.sub(r"\s*\([^)]*\)", "", b)
    b = b.split(";")[0].strip().rstrip(".")
    return b


def build(job, prof, first="", post_text=""):
    name = os.getenv("MY_NAME", "")
    phone, link = os.getenv("MY_PHONE", ""), os.getenv("MY_LINKEDIN", "")
    allb = _bullets(prof)
    if not (name and allb and re.sub(r"\D", "", phone) and len(re.sub(r"\D", "", phone)) >= 10):
        return None   # every email must carry her phone number
    ctx = f"{job.get('role','')} {post_text}"
    role = guess_role(job.get("role", ""), post_text) or "senior sales leadership"
    meta = {n: (h, rx) for n, _r, h, rx in THEMES}
    used, bullets, hooks = set(), [], []
    for th in pick_themes(ctx, 4):
        hook, brx = meta[th]
        for i, b in enumerate(allb):
            if i not in used and re.search(brx, b, re.I):
                used.add(i)
                bullets.append(b.rstrip(".") + ".")
                hooks.append(hook)
                break
        if len(bullets) == 3:
            break
    if len(bullets) < 2:
        return None
    comp = (job.get("company") or "").strip()
    city = (CITY.search(post_text or "") or [None])[0]
    where = f" in {city.title()}" if city else ""
    has_resume = bool(os.getenv("RESUME_JSON") or os.getenv("RESUME_PDF_B64"))
    body = (f"{'Hi ' + first if first else 'Hello'},\n\n"
            f"Applying for the {role} role{' at ' + comp if comp else ''}{where}. Why I'm a fit:\n"
            + "\n".join(f"\u2022 {crisp(b)}" for b in bullets)
            + (f"\n\nMy resume is attached, tailored to this role. Call me on {phone}." if has_resume
               else f"\n\nHappy to share my resume. Call me on {phone}.")
            + f"\n\n{OPT_OUT}\n\nThanks,\n{name}\n{phone}\n{link}\n")
    if not profile.numbers_ok(body, prof + " " + phone + " " + link):
        return None
    return {"subject": f"Application: {role} | {name}", "body": body}


def queue(roles_rows):
    from . import contacts, emailcheck
    prof = profile.load()
    guessed = contacts.guessed_set()
    suppressed = {r["email"].lower() for r in store.SUPPRESS.rows()}
    sent = {r["to_email"].lower() for r in store.SENT.rows()}
    new = []
    for r in roles_rows:
        c = (r.get("contact") or "").split(";")[0].strip().lower()
        if not c or c in suppressed or c in sent or c in guessed or not emailcheck.check(c)[0]:
            continue
        if r.get("verified_status") not in ("open", "unknown", "lead (login wall)") or int(r.get("fit_score") or 0) < MIN_SCORE:
            continue
        d = build({"role": r["role"], "company": r.get("company", "")}, prof, first_name(r.get("author", "")), r.get("jd", ""))
        if not d:
            continue
        new.append({"queued_at": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M"), "apply_url": r["apply_url"],
                    "role": r["role"], "company": r.get("company", ""), "to_email": c, "subject": d["subject"],
                    "body": d["body"], "approved": "", "status": "queued", "sent_at": "", "followups_sent": "0",
                    "last_followup_at": "", "message_id": "", "jd": (r.get("jd") or "")[:2500]})
        sent.add(c)
    return store.SENT.append(new, key="to_email")
