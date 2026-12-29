"""Free job sources. Every function returns a list of dicts and never raises."""
import os
import re
import requests
import feedparser
from pathlib import Path

import collections

UA = {"User-Agent": "Mozilla/5.0 (compatible; jobhunt/1.0)"}
ERR = collections.Counter()   # error class counts per source (no names, safe for public logs)
CFG = Path(__file__).resolve().parent.parent / "config"


def _lines(name):
    p = CFG / name
    return [l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")] if p.exists() else []


def _s(v):
    """Text from any value; NaN/None become ''."""
    if v is None or (isinstance(v, float) and v != v):
        return ""
    return str(v)


def _job(source, title, company, location, url, description="", posted=""):
    return {"source": source, "title": _s(title), "company": _s(company), "location": _s(location),
            "url": _s(url), "description": _s(description)[:4000], "posted": _s(posted)}


def jobspy_search(hours_old=72, results=15):
    out = []
    try:
        from jobspy import scrape_jobs
    except Exception as e:
        ERR["jobspy:import:" + type(e).__name__] += 1
        return out
    sites = ["linkedin", "indeed", "naukri", "glassdoor", "google"]
    plan = [(t, l) for t in _lines("titles.txt") for l in _lines("locations.txt")[:3]]
    plan += [(t, l) for t in _lines("titles_wide.txt") for l in ("India", "Remote India")]      # wider roles, India-wide and remote
    for term, loc in plan:
        if True:
            try:
                df = scrape_jobs(site_name=sites, search_term=term, google_search_term=f"{term} jobs in {loc} since yesterday",
                                 location=loc, results_wanted=results, hours_old=hours_old, country_indeed="India",
                                 linkedin_fetch_description=True, verbose=0)
            except Exception as e:
                ERR["jobspy:" + type(e).__name__] += 1
                try:
                    df = scrape_jobs(site_name=["linkedin", "indeed"], search_term=term, location=loc, results_wanted=results,
                                     hours_old=hours_old, country_indeed="India", verbose=0)
                except Exception as e2:
                    ERR["jobspy2:" + type(e2).__name__] += 1
                    continue
            if df is None or len(df) == 0:
                ERR["jobspy:empty"] += 1
                continue
            for _, r in df.iterrows():
                out.append(_job("jobspy:" + str(r.get("site", "")), r.get("title"), r.get("company"),
                                r.get("location"), r.get("job_url"), r.get("description"), r.get("date_posted")))
    return out


def ats_boards():
    out = []
    for line in _lines("ats_companies.txt"):
        if ":" not in line:
            continue
        kind, slug = [x.strip() for x in line.split(":", 1)]
        try:
            if kind == "greenhouse":
                d = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", headers=UA, timeout=20).json()
                for j in d.get("jobs", []):
                    out.append(_job("greenhouse", j.get("title"), slug, (j.get("location") or {}).get("name"),
                                    j.get("absolute_url"), "", j.get("updated_at")))
            elif kind == "lever":
                d = requests.get(f"https://api.lever.co/v0/postings/{slug}?mode=json", headers=UA, timeout=20).json()
                for j in (d if isinstance(d, list) else []):          # a missing board answers with a dict, not a list
                    out.append(_job("lever", j.get("text"), slug, (j.get("categories") or {}).get("location"),
                                    j.get("hostedUrl"), j.get("descriptionPlain"), j.get("createdAt")))
            elif kind == "ashby":
                r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", headers=UA, timeout=20)
                d = r.json() if r.status_code == 200 else {}
                for j in d.get("jobs", []):
                    out.append(_job("ashby", j.get("title"), slug, j.get("location"), j.get("jobUrl"),
                                    j.get("descriptionPlain"), j.get("publishedAt")))
        except Exception as e:
            ERR[f"ats:{kind}:{type(e).__name__}"] += 1
            continue
    return out


def adzuna():
    aid, key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    out = []
    if not (aid and key):
        return out
    for term in _lines("titles.txt"):
        try:
            d = requests.get("https://api.adzuna.com/v1/api/jobs/in/search/1", timeout=20, params={
                "app_id": aid, "app_key": key, "what": term, "where": "Nagpur", "distance": 300,
                "results_per_page": 20, "max_days_old": 14}).json()
            for j in d.get("results", []):
                out.append(_job("adzuna", j.get("title"), (j.get("company") or {}).get("display_name"),
                                (j.get("location") or {}).get("display_name"), j.get("redirect_url"),
                                j.get("description"), j.get("created")))
        except Exception:
            continue
    return out


def jooble():
    key = os.getenv("JOOBLE_KEY")
    out = []
    if not key:
        return out
    for term in _lines("titles.txt"):
        try:
            d = requests.post(f"https://jooble.org/api/{key}", json={"keywords": term, "location": "Nagpur"}, timeout=20).json()
            for j in d.get("jobs", []):
                out.append(_job("jooble", j.get("title"), j.get("company"), j.get("location"), j.get("link"),
                                re.sub("<[^>]+>", " ", j.get("snippet") or ""), j.get("updated")))
        except Exception:
            continue
    return out


def rss():
    out = []
    for url in [u.strip() for u in os.getenv("RSS_FEED_URLS", "").split(",") if u.strip()]:
        try:
            for e in feedparser.parse(url).entries:
                out.append(_job("rss", e.get("title"), "", "", e.get("link"), re.sub("<[^>]+>", " ", e.get("summary", "")),
                                e.get("published", "")))
        except Exception:
            continue
    return out


def _include_words():
    return [l.lower() for l in _lines("include_title.txt")]


def career_pages():
    """Best-effort: pull anchor text that looks like a job title from plain-HTML careers pages, in parallel.
    config/career_pages.txt lines are either `URL` or `Company | URL` (the name feeds the contact finder)."""
    out = []
    try:
        from bs4 import BeautifulSoup
    except Exception:
        return out
    inc = _include_words()
    items = []
    for line in _lines("career_pages.txt"):
        name, _, url = line.rpartition("|")
        items.append((name.strip(), url.strip()))

    def one(item):
        name, url = item
        got = []
        try:
            html = requests.get(url, headers=UA, timeout=12).text
            for a in BeautifulSoup(html, "html.parser").find_all("a", href=True):
                text = a.get_text(" ", strip=True)
                if 6 < len(text) < 90 and any(w in text.lower() for w in inc):
                    got.append(_job("careers", text, name, "", requests.compat.urljoin(url, a["href"])))
        except Exception as e:
            ERR["careers:" + type(e).__name__] += 1
        return got
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(8) as ex:
        for got in ex.map(one, items):
            out.extend(got)
    return out


def portals():
    """Best-effort scrape of India job-portal search pages (config/portals.txt). Many are script-rendered or block
    bots and return nothing; ERR shows which. Format per line: name | url template | href must contain."""
    out = []
    try:
        from bs4 import BeautifulSoup
    except Exception:
        return out
    inc = _include_words()
    for line in _lines("portals.txt"):
        try:
            name, tmpl, must = [x.strip() for x in line.split("|")]
        except ValueError:
            continue
        for term in _lines("titles.txt")[:8]:
            for loc in _lines("locations.txt")[:2]:
                url = (tmpl.replace("{q}", requests.utils.quote(term)).replace("{loc}", requests.utils.quote(loc))
                       .replace("{qs}", re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-"))
                       .replace("{locs}", re.sub(r"[^a-z0-9]+", "-", loc.lower().split(",")[0]).strip("-")))
                try:
                    r = requests.get(url, headers=UA, timeout=20)
                    if r.status_code >= 400:
                        ERR[f"portal:{name}:{r.status_code}"] += 1
                        continue
                    n0 = len(out)
                    for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=True):
                        text = a.get_text(" ", strip=True)
                        if must in a["href"] and 8 < len(text) < 140 and any(w in text.lower() for w in inc):
                            out.append(_job("portal:" + name, text, "", loc, requests.compat.urljoin(url, a["href"])))
                    if len(out) == n0:
                        ERR[f"portal:{name}:no-links"] += 1
                except Exception as e:
                    ERR[f"portal:{name}:{type(e).__name__}"] += 1
    return out


ALL = [jobspy_search, ats_boards, adzuna, jooble, rss, career_pages, portals]


def email_alerts():
    """Read job-alert emails (LinkedIn, Naukri, Indeed, foundit, iimjobs) and return their links as leads."""
    import imaplib, email, datetime
    user = os.getenv("ALERT_IMAP_USER") or os.getenv("SMTP_USER")
    pw = os.getenv("ALERT_IMAP_PASSWORD") or os.getenv("SMTP_APP_PASSWORD")
    out = []
    if not (user and pw):
        return out
    senders = ["linkedin.com", "naukri.com", "indeed.com", "foundit.in", "iimjobs.com", "shine.com"]
    try:
        imap = imaplib.IMAP4_SSL("imap.gmail.com")
        imap.login(user, pw)
        imap.select("INBOX")
        since = (datetime.date.today() - datetime.timedelta(days=3)).strftime("%d-%b-%Y")
        _, ids = imap.search(None, f'(SINCE "{since}")')
        for i in ids[0].split():
            _, data = imap.fetch(i, "(RFC822)")
            msg = email.message_from_bytes(data[0][1])
            if not any(s in (msg.get("From") or "").lower() for s in senders):
                continue
            body = ""
            for part in msg.walk():
                if part.get_content_type() in ("text/plain", "text/html"):
                    body += (part.get_payload(decode=True) or b"").decode(errors="ignore")
            for url in set(re.findall(r"https?://[^\s\"'<>]+", body)):
                if any(k in url.lower() for k in ["/jobs/view", "job-listings", "/job/", "jobdetail", "viewjob", "/j/"]):
                    out.append(_job("alert-email", msg.get("Subject", ""), "", "", url))
        imap.logout()
    except Exception:
        return out
    return out


ALL.append(email_alerts)


def linkedin_posts():
    """Free route: Google Custom Search (100 queries/day free) for LinkedIn hiring posts.
    Posts sit behind LinkedIn's sign-in wall, so these are leads: they cannot be opened or verified."""
    key, cx = os.getenv("GOOGLE_CSE_KEY"), os.getenv("GOOGLE_CSE_ID")
    out = []
    if not (key and cx):
        return out
    locs = ["Nagpur", "Maharashtra", "India"]
    for q in _lines("post_queries.txt"):
        for loc in locs:
            try:
                d = requests.get("https://www.googleapis.com/customsearch/v1", timeout=20, params={
                    "key": key, "cx": cx, "q": q.replace("{loc}", loc), "num": 10, "dateRestrict": "d14"}).json()
                for it in d.get("items", []):
                    out.append(_job("linkedin-post", it.get("title"), "", loc, it.get("link"), it.get("snippet")))
            except Exception:
                continue
    return out


ALL.append(linkedin_posts)


def apify_posts():
    """Paid: LinkedIn hiring-post search via Apify (harvestapi/linkedin-post-search).
    Capped three ways: queries per run, posts per query, and a daily dollar cap shared by all runs.
    Needs APIFY_TOKEN; skipped without it."""
    import datetime, time
    from . import apify_budget as ab
    token = os.getenv("APIFY_TOKEN")
    out = []
    if not token:
        return out
    roles_ = _lines("apify_roles.txt")
    forms = _lines("apify_queries.txt")
    pool = [f.replace("{r}", r) for f in forms for r in roles_]
    per_run = int(os.getenv("APIFY_POST_QUERIES", "8"))
    max_posts = int(os.getenv("APIFY_MAX_POSTS", "20"))
    posted = os.getenv("APIFY_POSTED_LIMIT", "24h")
    if not pool:
        return out
    now = datetime.datetime.utcnow()
    slot = now.timetuple().tm_yday * 2 + (1 if now.hour >= 6 else 0)   # a different slice of the pool each run
    start = (slot * per_run) % len(pool)
    queries = [pool[(start + i) % len(pool)] for i in range(min(per_run, len(pool)))]
    base = "https://api.apify.com/v2"
    today = ab.today_ist()
    for q in queries:
        left = ab.remaining(ab.TAB.rows(), today)
        if left < 0.03:
            print(f"apify: daily cap ${ab.DAILY_USD:.2f} reached, stopping")
            break
        usd, items, rid = None, [], None
        try:
            r = requests.post(f"{base}/acts/harvestapi~linkedin-post-search/runs", timeout=60,
                              params={"token": token, "maxTotalChargeUsd": round(left, 3)},
                              json={"searchQueries": [q], "maxPosts": max_posts, "postedLimit": posted, "sortBy": "date"})
            run = r.json().get("data", {}) if r.status_code < 300 else {}
            rid = run.get("id")
            deadline = time.time() + 300
            while rid and run.get("status") not in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT") and time.time() < deadline:
                time.sleep(8)
                run = requests.get(f"{base}/actor-runs/{rid}", params={"token": token}, timeout=30).json().get("data", {})
            if rid and run.get("status") not in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"):
                requests.post(f"{base}/actor-runs/{rid}/abort", params={"token": token}, timeout=30)
            usd = run.get("usageTotalUsd")
            if run.get("status") == "SUCCEEDED" and run.get("defaultDatasetId"):
                d = requests.get(f"{base}/datasets/{run['defaultDatasetId']}/items", timeout=60,
                                 params={"token": token, "clean": "true", "limit": max_posts})
                items = d.json() if d.status_code < 300 else []
        except Exception:
            pass
        finally:
            if rid:
                ab.record(usd if usd is not None else ab.FALLBACK_USD, "linkedin-post-search")
        for p in items if isinstance(items, list) else []:
            text = p.get("content") or ""
            link = p.get("linkedinUrl") or p.get("url") or ""
            extra = []
            for k in ("links", "externalLinks", "externalUrl", "articleUrl", "applyUrl", "attachments"):
                v = p.get(k)
                for x in (v if isinstance(v, list) else [v]):
                    x = x.get("url") or x.get("link") or "" if isinstance(x, dict) else x
                    if isinstance(x, str) and x.startswith("http"):
                        extra.append(x)
            text = text + ("\n" + "\n".join(dict.fromkeys(extra)) if extra else "")
            if not (text and link):
                continue
            j = _job("apify-post", text.strip().split("\n")[0][:140], "",
                     "", link, text, p.get("postedAt") if not isinstance(p.get("postedAt"), dict) else p["postedAt"].get("date"))
            mails = {e.lower() for e in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)}
            j["contact"] = ";".join(sorted(mails)[:3])
            j["author"] = (p.get("author") or {}).get("name", "")
            out.append(j)
    return out


ALL.append(apify_posts)
