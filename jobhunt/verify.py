"""Open a posting and decide whether it is still open. Quiet: returns data, prints nothing."""
import re
import requests
from .roles import parse_experience

UA = {"User-Agent": "Mozilla/5.0 (compatible; jobhunt/1.0)"}
CLOSED = ["no longer accepting", "position has been filled", "job is closed", "this job has expired",
          "job expired", "no longer available", "vacancy is closed", "applications are closed",
          "this position is closed", "job not found"]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BAD_EMAIL = ("noreply", "no-reply", "example.", ".png", ".jpg", ".gif", "sentry", "wixpress")
DATE = re.compile(r"(?:posted|date posted|published)[^0-9A-Za-z]{0,5}([A-Za-z0-9 ,/\-]{6,24})", re.I)


def classify(status_code, text):
    """Pure helper so it can be tested offline."""
    if status_code in (404, 410):
        return "closed"
    if status_code in (401, 403, 429) or status_code >= 500:
        return "blocked"
    low = (text or "").lower()
    if any(c in low for c in CLOSED):
        return "closed"
    if len(low) < 300:
        return "unknown"
    return "open"


def check(url, timeout=20):
    res = {"verified_status": "unknown", "experience": "", "posted_text": "", "contact": "", "page_text": ""}
    if not url:
        return res
    try:
        r = requests.get(url, headers=UA, timeout=timeout, allow_redirects=True)
    except Exception:
        res["verified_status"] = "blocked"
        return res
    res["verified_status"] = classify(r.status_code, r.text)
    lo, hi = parse_experience(r.text[:20000])
    if lo is not None:
        res["experience"] = f"{lo}-{hi}" if hi else f"{lo}+"
    res["page_text"] = re.sub(r"\s+", " ", re.sub(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", r.text, flags=re.S | re.I))[:2500]
    res["contact"] = ";".join(sorted({e.lower() for e in EMAIL.findall(r.text[:40000]) if not any(b in e.lower() for b in BAD_EMAIL)})[:3])
    m = DATE.search(r.text[:20000])
    if m:
        res["posted_text"] = m.group(1).strip()
    return res
