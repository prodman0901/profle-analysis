"""Role filtering and fit scoring. Pure functions, no network."""
import re
from pathlib import Path

CFG = Path(__file__).resolve().parent.parent / "config"


def _lines(name):
    p = CFG / name
    if not p.exists():
        return []
    return [l.strip().lower() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#")]


INCLUDE = _lines("include_title.txt")
EXCLUDE = _lines("exclude_title.txt")
TRAVEL = _lines("travel_words.txt")
INDUSTRY = _lines("industry_words.txt")

_RANGE = re.compile(r"(\d{1,2})\s*(?:-|to|–)\s*(\d{1,2})\s*\+?\s*(?:years|yrs|year|yr)", re.I)
_PLUS = re.compile(r"(\d{1,2})\s*\+\s*(?:years|yrs|year|yr)", re.I)
_MIN = re.compile(r"(?:minimum|min\.?|at least)\s*(\d{1,2})\s*(?:years|yrs|year|yr)", re.I)


def parse_experience(text):
    """Return (min_years, max_years) or (None, None). max may be None."""
    if not text:
        return None, None
    m = _RANGE.search(text)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = _PLUS.search(text) or _MIN.search(text)
    if m:
        return int(m.group(1)), None
    return None, None


def title_ok(title):
    t = (title or "").lower()
    if not t:
        return False
    if any(re.search(r"\b" + re.escape(w) + r"\b", t) for w in EXCLUDE):
        return False
    return any(w in t for w in INCLUDE)


def experience_ok(text, floor_max=8, floor_min=5):
    """Drop roles clearly below her level. Unknown experience is kept."""
    lo, hi = parse_experience(text)
    if lo is None:
        return True
    if hi is not None:
        return hi >= floor_max
    return lo >= floor_min


def india_ok(location, text=""):
    blob = f"{location or ''} {text[:300]}".lower()
    foreign = ["united states", "usa", "uk,", "united kingdom", "dubai", "uae", "singapore", "canada", "australia"]
    if any(f in blob for f in foreign) and "india" not in blob:
        return False
    return True


WIDE = ['talent acquisition', 'recruitment', 'training', 'learning and development', 'l&d', 'customer success', 'customer support',
        'customer service', 'client relationship', 'inside sales', 'operations manager', 'operations team lead', 'operations head',
        'franchise', 'partner onboarding', 'wealth', 'relationship manager', 'business development manager', 'channel partner']


def score(job):
    """0-100 fit score from title, place, travel, industry, experience."""
    title = (job.get("title") or "").lower()
    text = f"{title} {job.get('description') or ''}".lower()
    loc = (job.get("location") or "").lower()
    s = 0
    for w, pts in [("head", 20), ("cluster", 20), ("zonal", 20), ("regional", 18), ("area", 12), ("branch", 12), ("state", 15), ("territory", 10)]:
        if w in title:
            s = max(s, pts)
    if any(w in title for w in WIDE):
        s = max(s, 45)                       # wider roles that reuse her skills: lower base than the insurance leadership roles
    if "remote" in loc or "remote" in title or "work from home" in text[:600]:
        s += 15
    if "nagpur" in loc:
        s += 25
    elif any(x in loc for x in ["maharashtra", "madhya pradesh", "chhattisgarh"]):
        s += 12
    elif "india" in loc or "remote" in loc:
        s += 4
    if any(w in text for w in TRAVEL):
        s += 8
    if sum(1 for w in INDUSTRY if w in text) >= 1:
        s += 12
    lo, hi = parse_experience(text)
    if lo is not None and (hi is None or hi >= 8):
        s += 15
    if any(w in text for w in ["agency", "recruit", "team", "channel"]):
        s += 10
    return min(s, 100)


POST_SOURCES = ("apify-post", "linkedin-post")


def keep(job):
    text = f"{job.get('title','')} {job.get('description') or ''}"
    if job.get("source") in POST_SOURCES:
        low = text.lower()
        bad = any(re.search(r"\b" + re.escape(w) + r"\b", low[:300]) for w in ["intern", "interns", "internship", "trainee", "trainees", "fresher", "freshers"])
        return (not bad) and any(w in low for w in INCLUDE) and experience_ok(text) and india_ok(job.get("location"), job.get("description") or "")
    return title_ok(job.get("title")) and experience_ok(text) and india_ok(job.get("location"), job.get("description") or "")
