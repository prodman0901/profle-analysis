"""Per-role resume PDF in a fixed layout (ReportLab). Only CONTENT is tailored to the job description:
section/bullet order, which summary sentences lead, which phrases are bold, and curated alias wording for skills.
Facts are never invented: every sentence and number comes from the private RESUME_JSON (env), never from this repo.
Layout constants reproduce the original resume's geometry."""
import io
import json
import os
import re
from reportlab.pdfgen import canvas
from reportlab.pdfbase.pdfmetrics import stringWidth

W, H = 595.2755905511812, 841.8897637795277
NAVY, TEAL, DARKTEAL = (0.17255, 0.24314, 0.31373), (0.10196, 0.73725, 0.61176), (0x17 / 255, 0xA5 / 255, 0x89 / 255)
BOX = (0.14118, 0.2, 0.25882)
GRID = (0.23922, 0.31765, 0.4)
INK, HEAD, GREY = (0x2C / 255,) * 3, (0x2C / 255, 0x3E / 255, 0x50 / 255), (0x7F / 255, 0x8C / 255, 0x8D / 255)
SIDE_TXT, PALE, LABEL = (0xEC / 255, 0xF0 / 255, 0xF1 / 255), (0xD5 / 255, 0xF5 / 255, 0xE3 / 255), (0xBD / 255, 0xC3 / 255, 0xC7 / 255)
RIGHT_EDGE = 558.4   # rules end here
WRAP_RIGHT = 560.2   # natural line width limit; lines are then justified to RIGHT_EDGE (calibrated against the original)
HDR_RIGHT = 548.52   # header contact lines
DATE_RIGHT = 563.1   # job dates
YEAR_RIGHT = 565.2756   # education years
MAIN_X = 181.4
STOP = set("a an and the of to in for with on at by is are be as or from this that you your our we will can has have it its into their they".split())


# ---------- text helpers ----------
def runs(text):
    """'a **b** c' -> [('a ', False), ('b', True), (' c', False)]"""
    out = []
    for i, part in enumerate(re.split(r"\*\*", text)):
        if part:
            out.append((part, i % 2 == 1))
    return out


def plain(text):
    return text.replace("**", "")


def wrap(text, width, size, first_prefix=""):
    """Greedy wrap of marked-up text into lines of runs. Returns list of lists of (text,bold)."""
    toks = []
    for seg, bold in runs(first_prefix + text):
        for w in re.findall(r"\S+|\s+", seg):
            toks.append((w, bold))
    lines, cur, cw = [], [], 0.0
    for w, bold in toks:
        f = "Helvetica-Bold" if bold else "Helvetica"
        ww = stringWidth(w, f, size)
        if w.isspace():
            if cur:
                cur.append((w, bold)); cw += ww
            continue
        if cur and cw + ww > width + 0.01:
            while cur and cur[-1][0].isspace():
                cw -= stringWidth(*_fw(cur.pop()), size)
            lines.append(cur); cur, cw = [], 0.0
        cur.append((w, bold)); cw += ww
    while cur and cur[-1][0].isspace():
        cur.pop()
    if cur:
        lines.append(cur)
    return [merge(l) for l in lines]


def _fw(run):
    return run[0], "Helvetica-Bold" if run[1] else "Helvetica"


def merge(line):
    out = []
    for t, b in line:
        if out and out[-1][1] == b:
            out[-1] = (out[-1][0] + t, b)
        else:
            out.append((t, b))
    return out


def draw_runs(c, x, y, line, size, color, justify_to=None):
    """Draw runs word by word. With justify_to, spaces stretch (or tighten a hair) so the line ends exactly there."""
    c.setFillColorRGB(*color)
    toks = []
    for t, b in line:
        toks.extend((w, b) for w in re.findall(r"\S+|\s+", t))
    extra = 0.0
    if justify_to is not None:
        nat = sum(stringWidth(w, "Helvetica-Bold" if b else "Helvetica", size) for w, b in toks)
        gaps = sum(1 for w, _ in toks if w.isspace())
        if gaps:
            extra = (justify_to - x - nat) / gaps
    for w, b in toks:
        f = "Helvetica-Bold" if b else "Helvetica"
        if not w.isspace():
            c.setFont(f, size)
            c.drawString(x, y, w)
        x += stringWidth(w, f, size) + (extra if w.isspace() else 0.0)


# ---------- tailoring ----------
def tokens(text):
    return {w for w in re.findall(r"[a-z][a-z&\-]{2,}", (text or "").lower()) if w not in STOP}


def phrases_hit(jd_low, phrases):
    return [p for p in phrases if p and p.lower() in jd_low]


def item_score(jd_low, jd_tok, item):
    """Relevance of a bullet/skill/summary part to the JD: curated tags and aliases weigh most."""
    tags = [t.lower() for t in item.get("tags", [])] + [a.lower() for a in item.get("aliases", [])]
    s = 3 * sum(1 for t in tags if t in jd_low)
    s += len(tokens(plain(item.get("text", item.get("label", "")))) & jd_tok) * 0.5
    return s


def emphasise(text, jd_low, item):
    """Bold JD-matching phrases that already occur in the text, expanded to whole words. Wording is unchanged."""
    cands = [t for t in item.get("tags", []) + item.get("aliases", []) if t.lower() in jd_low]
    done = 0
    for p in sorted(set(cands), key=len, reverse=True):
        if done >= 3:
            break
        m = re.search(r"(?<![A-Za-z0-9])" + re.escape(p) + r"[A-Za-z]*", text, re.I)
        if m and not _inside_bold(text, m.start(), m.end()) and "**" not in text[m.start():m.end()]:
            text = text[:m.start()] + "**" + text[m.start():m.end()] + "**" + text[m.end():]
            done += 1
    return text


def _inside_bold(text, a, b):
    return text[:a].count("**") % 2 == 1


def stable_sorted(items, key):
    return sorted(items, key=lambda it: -key(it[1]) if True else 0) if False else [x for _, x in sorted(enumerate(items), key=lambda p: (-key(p[1]), p[0]))]


def tailor(data, jd=""):
    """Return a new data dict with content ordered/emphasised for the JD. jd='' leaves the original unchanged."""
    d = json.loads(json.dumps(data))
    jd_low = (jd or "").lower()
    if not jd_low.strip():
        return d
    jd_tok = tokens(jd_low)
    sc = lambda it: item_score(jd_low, jd_tok, it)
    # headline: pick the truest descriptor that matches the JD best (all variants are curated and true)
    hv = d.get("headline_variants") or []
    if hv:
        best = max(enumerate(hv), key=lambda p: (sc(p[1]), -p[0]))[1]
        d["headline_mid"] = best["text"]
    # summary: first `fixed` parts stay first; the rest ordered by relevance
    parts = d["summary"]
    fixed = d.get("summary_fixed", 2)
    d["summary"] = parts[:fixed] + stable_sorted(parts[fixed:], sc)
    for p in d["summary"]:
        p["text"] = emphasise(p["text"], jd_low, p)
    # skills and products: relevance order; curated alias wording when the JD uses it
    for key in ("skills", "products"):
        items = stable_sorted(d.get(key, []), sc)
        for it in items:
            hit = phrases_hit(jd_low, it.get("aliases", []))
            if hit and it["label"].lower() not in jd_low:
                it["label"] = hit[0]
        d[key] = items
    # experience bullets: order by relevance within each job; keep every bullet
    for job in d["experience"]:
        job["bullets"] = stable_sorted(job["bullets"], sc)
        for b in job["bullets"]:
            b["text"] = emphasise(b["text"], jd_low, b)
    return d


# ---------- layout ----------
def _rule(c, x1, x2, y, color, w=0.5):
    c.setStrokeColorRGB(*color); c.setLineWidth(w); c.line(x1, H - y, x2, H - y)


def _header(c, text, x, y, size, color):
    c.setFillColorRGB(*color); c.setFont("Helvetica-Bold", size); c.drawString(x, H - y, text)


def render(data):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    ct = data["contact"]
    # backgrounds
    c.setFillColorRGB(*NAVY); c.rect(0, 0, 170.0787, H, stroke=0, fill=1)
    c.setFillColorRGB(*TEAL); c.rect(0, H - 73.7007, W, 73.7007, stroke=0, fill=1)
    # header
    c.setFillColorRGB(1, 1, 1); c.setFont("Helvetica-Bold", 20); c.drawString(46.8, H - 28.1, data["name"])
    sub_a = f"{data['headline_title']} | {data.get('headline_mid') or data['headline_mid_default']} | "
    c.setFillColorRGB(*PALE); c.setFont("Helvetica", 8.5); c.drawString(46.8, H - 41.6, sub_a)
    c.setFont("Helvetica-Bold", 8.5); c.drawString(46.8 + stringWidth(sub_a, "Helvetica", 8.5), H - 41.6, data["headline_tail"])
    c.setFillColorRGB(1, 1, 1); c.setFont("Helvetica", 7)
    for y, t in zip((15.1, 28.1, 41.1), (ct["email"], f"{ct['phone']} | {ct['city_short']}", ct["languages"])):
        c.drawRightString(HDR_RIGHT, H - y, t)
    # stat box
    c.setFillColorRGB(*BOX); c.rect(15.5906, H - 141.8741, 141.7323, 54.0, stroke=0, fill=1)
    c.setStrokeColorRGB(*GRID); c.setLineWidth(0.5)
    c.rect(15.5906, H - 141.8741, 141.7323, 54.0, stroke=1, fill=0); c.line(15.5906, H - 114.8741, 157.3228, H - 114.8741)
    centers = (51.1, 122.0)
    for i, (val, lab) in enumerate(data["stats"][:4]):
        cx, row = centers[i % 2], i // 2
        c.setFillColorRGB(*TEAL); c.setFont("Helvetica-Bold", 14); c.drawCentredString(cx, H - (102.9 + 27 * row), val)
        c.setFillColorRGB(*LABEL); c.setFont("Helvetica", 6); c.drawCentredString(cx, H - (112.9 + 27 * row), lab)
    # sidebar sections
    y = 157.4
    def side(title, lines, step=10.0, rich=False):
        nonlocal y
        _header(c, title, 17.0, y, 7.5, TEAL)
        _rule(c, 17.0079, 155.9055, y + 5.0, GRID)
        yy = y + 14.0
        for ln in lines:
            if rich:
                draw_runs(c, 17.0, H - yy, merge([(t, b) for t, b in runs(ln)]), 7, SIDE_TXT)
            else:
                c.setFillColorRGB(*SIDE_TXT); c.setFont("Helvetica", 7); c.drawString(17.0, H - yy, ln)
            yy += step
        y = yy - step + 15.5
    side("CONTACT", [ct["email"], ct["phone"], ct["city_long"], ct["dob"], ct["nationality"], ct["status"]])
    side("CORE SKILLS", ["- " + s["label"] for s in data["skills"]])
    side("PRODUCTS", ["- " + s["label"] for s in data["products"]])
    side("AWARDS", ["- " + a for a in data["awards"]], step=11.0, rich=True)
    # main column
    y = 96.4
    _header(c, "PROFESSIONAL PROFILE", MAIN_X, y, 8.5, HEAD); _rule(c, MAIN_X, RIGHT_EDGE, y + 5.5, TEAL)
    y += 15.0
    para = " ".join(p["text"] for p in data["summary"])
    lines = wrap(para, WRAP_RIGHT - MAIN_X, 7.5)
    for i, ln in enumerate(lines):
        draw_runs(c, MAIN_X, H - y, ln, 7.5, INK, RIGHT_EDGE if i < len(lines) - 1 else None); y += 10.5
    y = y - 10.5 + 16.5
    _header(c, "PROFESSIONAL EXPERIENCE", MAIN_X, y, 8.5, HEAD); _rule(c, MAIN_X, RIGHT_EDGE, y + 5.5, TEAL)
    y += 20.0
    for job in data["experience"]:
        two_line = job.get("style") == "company_in_title"
        c.setFillColorRGB(*INK); c.setFont("Helvetica-Bold", 8.5); c.drawString(176.7, H - y, job["title"])
        if not two_line:
            c.setFillColorRGB(*GREY); c.setFont("Helvetica-Oblique", 7); c.drawRightString(DATE_RIGHT, H - (y - 1.5), job["dates"])
            y += 10.0
            c.setFillColorRGB(*DARKTEAL); c.setFont("Helvetica-Bold", 7.5); c.drawString(MAIN_X, H - y, job["company"])
        else:
            y += 10.0
            c.setFillColorRGB(*DARKTEAL); c.setFont("Helvetica-Bold", 7.5); c.drawString(MAIN_X, H - y, job["dates"])
        y += 10.0
        for b in job["bullets"]:
            bl = wrap(b["text"], WRAP_RIGHT - 188.4, 7.5, "- ")
            for i, ln in enumerate(bl):
                draw_runs(c, 188.4, H - y, ln, 7.5, INK, RIGHT_EDGE if i < len(bl) - 1 else None); y += 10.5
        y = y - 10.5 + 17.5
    y += 1.0
    _header(c, "EDUCATION", MAIN_X, y, 8.5, HEAD); _rule(c, MAIN_X, RIGHT_EDGE, y + 5.5, TEAL)
    y += 18.0
    for e in data["education"]:
        c.setFillColorRGB(*INK); c.setFont("Helvetica-Bold", 7.5); c.drawString(174.7, H - y, e["text"])
        c.setFillColorRGB(*GREY); c.setFont("Helvetica-Oblique", 7); c.drawRightString(YEAR_RIGHT, H - (y - 0.5), e["year"]); y += 14.0
    c.showPage(); c.save()
    return buf.getvalue()


def load():
    raw = os.getenv("RESUME_JSON", "")
    return json.loads(raw) if raw.strip() else None


def make(jd="", data=None):
    """PDF bytes tailored to jd, or None when no RESUME_JSON is configured."""
    data = data or load()
    return render(tailor(data, jd)) if data else None
