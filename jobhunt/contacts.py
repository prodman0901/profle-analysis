"""Company contact finder (free). For roles with no contact email, look up the company's own site and keep the
hiring-type addresses it publishes (careers@, hr@, recruitment@ ...), same domain only. Results, including 'none found',
are remembered in the `company_contacts` tab so each company is looked up once (re-checked after CONTACT_STALE_DAYS)."""
import datetime
import os
import re
from concurrent.futures import ThreadPoolExecutor
import requests
from . import store

UA = {"User-Agent": "Mozilla/5.0 (compatible; jobhunt/1.0)"}
EMAIL_ANY = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
HIRING = {"careers", "career", "jobs", "job", "hr", "hiring", "talent", "recruitment", "recruitments", "recruiter", "recruiting",
          "recruit", "people", "join", "joinus", "work", "workwithus", "apply", "resume", "resumes", "cv", "talentacquisition",
          "ta", "humanresources", "humanresource", "peopleops", "hrindia", "careersindia", "jobsindia", "hrteam", "hrd", "hrhead",
          "hrmanager", "talentteam", "careersteam", "hiringteam", "peopleteam"}
PAGES = ["", "/careers", "/jobs", "/contact", "/contact-us", "/about", "/about-us", "/join-us", "/careers/", "/work-with-us", "/join"]
THIRD = re.compile(r"(gmail|yahoo|outlook|hotmail|example|sentry|wixpress|godaddy|domain)\.", re.I)
SUFFIX = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|llc|corp|corporation|india|co)\b\.?", re.I)
SKIP = re.compile(r"confidential|undisclosed|consultanc|staffing|recruit|placement|manpower|hr solutions|job|naukri|linkedin", re.I)
COLS = ["company", "domain", "emails", "checked", "guessed", "guessed_on"]
TAB = store.Tab("company_contacts", COLS)
MAX_LOOKUPS = int(os.getenv("CONTACT_LOOKUP_MAX") or "120")


def _get(url, timeout=6):
    try:
        r = requests.get(url, headers=UA, timeout=timeout)
        return r.text if r.status_code < 400 else ""
    except Exception:
        return ""


def _deob(t):
    t = re.sub(r"\s*[\[(]\s*at\s*[\])]\s*", "@", t, flags=re.I)
    return re.sub(r"\s*[\[(]\s*dot\s*[\])]\s*", ".", t, flags=re.I)


def guess_domain(name):
    words = re.findall(r"[a-z0-9]{3,}", SUFFIX.sub(" ", name.lower()))
    if not words:
        return ""
    slugs = list(dict.fromkeys(["".join(words), words[0]]))
    for slug in slugs:
        for tld in (".com", ".in", ".co.in"):
            dom = slug + tld
            html = _get("https://" + dom).lower()[:30000]
            if html and all(w in html for w in words[:2]):
                return dom
    return ""


def site_emails(domain):
    found = []
    for p in PAGES:
        html = _get(f"https://{domain}{p}") or _get(f"https://www.{domain}{p}")
        for e in EMAIL_ANY.findall(_deob(html)):
            e = e.lower().strip(".")
            local, _, d = e.partition("@")
            if (d == domain or d.endswith("." + domain)) and re.sub(r"[.\-_]", "", local) in HIRING and not THIRD.search(e) and e not in found:
                found.append(e)
        if len(found) >= 2:
            break
    return found[:3]


def _look(name):
    try:
        dom = guess_domain(name)
        return name, dom, site_emails(dom) if dom else []
    except Exception:
        return name, "", []


GUESS_LOCALS = ["careers", "hr", "recruitment", "jobs", "talent", "hiring"]     # tried in this order, one new pattern per company after a bounce
GUESS_PER_DAY = int(os.getenv("GUESS_PER_DAY") or "50")
GUESS_MIN_SCORE = int(os.getenv("GUESS_MIN_SCORE") or "50")


def has_mx(domain):
    try:
        import dns.resolver
        return bool(list(dns.resolver.resolve(domain, "MX", lifetime=6)))
    except Exception:
        return False


def next_guess(domain, tried, blocked):
    """Next untried hiring pattern at this domain that has not bounced/opted out, or ''."""
    for loc in GUESS_LOCALS:
        a = f"{loc}@{domain}"
        if a not in tried and a not in blocked:
            return a
    return ""


def lookup(names):
    """-> {company.lower(): [emails]}; looks up new companies (capped per run) and remembers every result."""
    cache = TAB.rows()
    known = {r["company"].lower(): [e for e in str(r.get("emails", "")).split(",") if e.strip()] for r in cache if r.get("company")}
    todo, seen = [], set()
    for n in names:
        k = (n or "").strip().lower()
        if k and k not in known and k not in seen and len(k) > 2 and not SKIP.search(k):
            seen.add(k)
            todo.append(n.strip())
    todo = todo[:MAX_LOOKUPS]
    if todo:
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(_look, todo))
        today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        TAB.save_all(cache + [{"company": n, "domain": d, "emails": ", ".join(e), "checked": today} for n, d, e in res])
        for n, d, e in res:
            known[n.lower()] = e
        print(f"contacts: looked up {len(todo)} companies, {sum(1 for _, _, e in res if e)} published a hiring address")
    return known


def enrich(min_score=50):
    """Fill empty `contact` on stored roles from company sites. Returns roles rows (all) for drafting."""
    rows = store.ROLES.rows()
    need = [r for r in rows if not str(r.get("contact", "")).strip() and r.get("company")
            and r.get("verified_status") != "closed" and int(r.get("fit_score") or 0) >= min_score]
    # best-scoring companies first so the per-run cap goes to the most relevant ones
    names = list(dict.fromkeys(r["company"] for r in sorted(need, key=lambda r: -int(r.get("fit_score") or 0))))
    known = lookup(names)
    n = checked = 0
    def fill(r, addr):
        nonlocal n, checked
        r["contact"] = addr
        n += 1
        if r.get("verified_status") == "not checked" and checked < 40:      # confirm the role is still open before any email
            checked += 1
            from . import verify
            v = verify.check(r["apply_url"])
            r["verified_status"], r["experience"] = v["verified_status"], v["experience"] or r.get("experience", "")
            if not r.get("jd"):
                r["jd"] = v.get("page_text", "")[:2500]
    for r in need:
        e = known.get(r["company"].strip().lower())
        if e:
            fill(r, e[0])
    # guessed addresses (published ones always win): capped per day, verified domain with mail servers, never agencies
    cache = TAB.rows()
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    used = sum(1 for c in cache if c.get("guessed_on") == today and c.get("guessed"))
    blocked = {r["email"].lower() for r in store.SUPPRESS.rows()}
    by = {c["company"].lower(): c for c in cache if c.get("company")}
    g = 0
    for r in sorted(need, key=lambda r: -int(r.get("fit_score") or 0)):
        if used >= GUESS_PER_DAY:
            break
        if r.get("contact") or int(r.get("fit_score") or 0) < GUESS_MIN_SCORE:
            continue
        c = by.get(r["company"].strip().lower())
        if not c or not c.get("domain") or SKIP.search(r["company"]) or str(c.get("emails", "")).strip():
            continue
        tried = [x for x in str(c.get("guessed", "")).split(",") if x]
        if tried and today == c.get("guessed_on"):
            continue                                                   # one new guess per company per day
        if tried and tried[-1] not in blocked:
            r["contact"] = tried[-1]                                   # earlier guess has not bounced: keep using it
            n += 1
            continue
        if len(tried) >= len(GUESS_LOCALS) or not has_mx(c["domain"]):
            continue
        a = next_guess(c["domain"], tried, blocked)
        if a:
            c["guessed"], c["guessed_on"] = ",".join(tried + [a]), today
            fill(r, a)
            used += 1
            g += 1
    if g:
        TAB.save_all(cache)
    print(f"contacts: guessed {g} addresses")
    if n:
        store.ROLES.save_all(rows)
    print(f"contacts: filled {n} roles")
    return rows
