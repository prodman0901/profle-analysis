"""Auto-apply (lean port of ResearchL's apply.py). For roles whose own application page we can reach (the role link, or a
link found inside a LinkedIn post), open it in a headless browser, fill the standard fields (name, email, phone, LinkedIn,
city, experience) and upload the role-tailored resume. It never solves captchas and never guesses answers to screening
questions: if anything required is left unfilled, or a captcha/login is present, nothing is submitted and the role goes to
the `assisted_apply` tab for her to finish in one click.
Live by default; APPLY_LIVE=false pauses it (forms are filled but nothing is submitted)."""
import datetime
import os
import re
import tempfile
from . import store

LIVE = (os.getenv("APPLY_LIVE") or "true").lower() == "true"     # live by default; set the repo variable APPLY_LIVE=false to pause
MAX_PER_RUN = int(os.getenv("APPLY_MAX_PER_RUN") or "15")
MIN_SCORE = int(os.getenv("APPLY_MIN_SCORE") or "55")
BOARD = re.compile(r"linkedin\.|naukri\.|indeed\.|iimjobs\.|glassdoor\.|shine\.|foundit\.|timesjobs\.|apna\.|instahyre\.|facebook\.|instagram\.|twitter\.|x\.com|t\.co/|youtube\.", re.I)
URL = re.compile(r"https?://[^\s<>\"')\]]+")
CAPTCHA = "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], .g-recaptcha, .h-captcha"
CONSENT = re.compile(r"agree|consent|privacy|terms|acknowledge|data processing|i have read|gdpr|accept|certify|confirm", re.I)
SUCCESS = re.compile(r"thank you for (applying|your (application|interest))|application (has been )?(submitted|received|sent)|successfully (submitted|applied)|we.ve received your|response has been recorded", re.I)
FIELDS = [(r"first.?name|given.?name", "first"), (r"last.?name|sur.?name|family.?name", "last"),
          (r"full.?name|^name$|your name|candidate name|applicant name", "name"), (r"e-?mail", "email"),
          (r"phone|mobile|contact (number|no)|whatsapp", "phone"), (r"linkedin", "linkedin"),
          (r"current (location|city)|^location|\bcity\b", "city"), (r"total (work )?experience|years of experience|experience \(?years", "exp")]
LOG = store.Tab("apply_log", ["apply_url", "company", "role", "when", "result", "reason"])
ASSIST = store.Tab("assisted_apply", ["apply_url", "company", "role", "why not auto", "added"])


def me():
    name = os.getenv("MY_NAME", "")
    parts = name.split()
    return {"name": name, "first": parts[0] if parts else "", "last": " ".join(parts[1:]) or (parts[0] if parts else ""),
            "email": os.getenv("MY_EMAIL") or os.getenv("SMTP_USER", ""), "phone": os.getenv("MY_PHONE", ""),
            "linkedin": os.getenv("MY_LINKEDIN", ""), "city": os.getenv("MY_CITY") or "Nagpur", "exp": os.getenv("MY_EXP_YEARS") or "12"}


SHORT = re.compile(r"lnkd\.in|bit\.ly|tinyurl|goo\.gl|t\.co|rebrand\.ly|cutt\.ly|forms\.gle|buff\.ly|ow\.ly", re.I)


def _resolve(u):
    """Follow a shortened link to where it lands."""
    try:
        import requests
        return requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=10, allow_redirects=True).url
    except Exception:
        return u


def target(row, resolve=True):
    """The employer page to apply on: the role link if it is not a job board, else a link found in the post text
    (shortened links are followed first)."""
    for u in [row.get("apply_url", "")] + URL.findall(row.get("jd", "") + " " + row.get("post_text", "")):
        u = (u or "").rstrip(".,;")
        if not u.startswith("http"):
            continue
        if resolve and SHORT.search(u):
            u = _resolve(u)
        if not BOARD.search(u):
            return u
    return ""


def key_for(label):
    for rx, k in FIELDS:
        if re.search(rx, label or "", re.I):
            return k
    return ""


def fill(page, who, resume_path):
    """-> (unfilled_required_labels, filled_count). Standard fields only."""
    unfilled, filled = [], 0
    for el in page.query_selector_all("input, textarea, select"):
        try:
            if not el.is_visible() or el.is_disabled():
                continue
            typ = (el.get_attribute("type") or el.evaluate("e=>e.tagName").lower()).lower()
            if typ in ("hidden", "submit", "button", "image", "reset", "search"):
                continue
            label = " ".join(filter(None, [el.get_attribute("aria-label"), el.get_attribute("placeholder"), el.get_attribute("name"),
                                           el.get_attribute("id"),
                                           el.evaluate("e=>{const l=e.labels&&e.labels[0];return l?l.innerText:(e.closest('label')||{}).innerText||''}")]))
            required = el.get_attribute("required") is not None or el.get_attribute("aria-required") == "true"
            if typ == "file":
                if resume_path:
                    el.set_input_files(resume_path); filled += 1
                elif required:
                    unfilled.append("resume")
                continue
            if typ == "checkbox":
                if CONSENT.search(label) or required:
                    if CONSENT.search(label):
                        el.check(); filled += 1
                    else:
                        unfilled.append(label[:40])
                continue
            if typ == "radio":
                if required:
                    unfilled.append(label[:40])
                continue
            k = key_for(label)
            val = who.get(k, "") if k else ""
            if val and el.evaluate("e=>e.tagName").lower() != "select":
                el.fill(val); filled += 1
            elif el.input_value() == "" and required:
                unfilled.append(label[:40] or typ)
        except Exception:
            continue
    return unfilled, filled


def apply_one(browser, row, who):
    """-> (result, reason). result in submitted | filled (dry) | assisted"""
    url = target(row)
    if not url:
        return "assisted", "no employer application link (job-board or login-only)"
    from . import resume
    pdf = resume.make(row.get("jd", ""))
    path = ""
    if pdf:
        d = tempfile.mkdtemp(prefix="res_")
        path = os.path.join(d, f"{who['name'] or 'Resume'} Resume.pdf")
        open(path, "wb").write(pdf)
    pg = browser.new_page()
    try:
        pg.goto(url, wait_until="domcontentloaded", timeout=30000)
        pg.wait_for_timeout(2500)
        if pg.query_selector(CAPTCHA):
            return "assisted", "captcha"
        if pg.query_selector("input[type=password]"):
            return "assisted", "login required"
        unfilled, filled = fill(pg, who, path)
        if filled < 2:
            return "assisted", "no standard application form found"
        if unfilled:
            return "assisted", "needs answers: " + ", ".join(dict.fromkeys(unfilled))[:120]
        if not LIVE:
            return "filled", "dry run: form filled, not submitted"
        btn = pg.query_selector("button[type=submit], input[type=submit], button:has-text('Submit'), button:has-text('Apply'), button:has-text('Send')")
        if not btn:
            return "assisted", "no submit button"
        btn.click()
        pg.wait_for_timeout(4000)
        if SUCCESS.search(pg.inner_text("body")[:6000]):
            return "submitted", ""
        return "assisted", "submit not confirmed"
    except Exception as e:
        return "assisted", f"error {type(e).__name__}"
    finally:
        pg.close()


def run():
    who = me()
    if not (who["name"] and who["email"] and re.sub(r"\D", "", who["phone"])):
        print("apply: profile not configured")
        return
    rows = store.ROLES.rows()
    done = {r["apply_url"] for r in LOG.rows()}
    todo = [r for r in rows if r.get("status", "").startswith("To do") and int(r.get("fit_score") or 0) >= MIN_SCORE
            and r["apply_url"] not in done and r.get("verified_status") != "closed"]
    todo = [r for r in sorted(todo, key=lambda r: -int(r.get("fit_score") or 0)) if target(r)][:MAX_PER_RUN]
    if not todo:
        print("apply: nothing to do")
        from . import runlog
        runlog.log("apply", "nothing to do")
        return
    from playwright.sync_api import sync_playwright
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    logs, assist, stats = [], [], {"submitted": 0, "filled": 0, "assisted": 0}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for r in todo:
            res, why = apply_one(browser, r, who)
            stats[res] += 1
            logs.append({"apply_url": r["apply_url"], "company": r.get("company", ""), "role": r["role"], "when": now, "result": res, "reason": why})
            if res == "assisted":
                assist.append({"apply_url": target(r) or r["apply_url"], "company": r.get("company", ""), "role": r["role"], "why not auto": why, "added": now})
            if res == "submitted":
                r["status"] = "Applied (auto)"
        browser.close()
    if stats["submitted"]:
        store.ROLES.save_all(rows)
    LOG.append(logs)
    ASSIST.append(assist, key="apply_url")
    summary = "apply: " + " ".join(f"{k}={v}" for k, v in stats.items()) + f" live={LIVE}"
    print(summary)
    from . import runlog
    runlog.log("apply", summary)
