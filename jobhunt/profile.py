"""Reads the private experience bank from env PROFILE_MD (never from the repo)."""
import os
import re


def load():
    return os.getenv("PROFILE_MD", "")


def sections(text):
    """Return [{'title','tags','bullets'}] from '## ' sections with a 'Relevant for:' line."""
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith("## "):
            cur = {"title": line[3:].strip(), "tags": [], "bullets": []}
            out.append(cur)
        elif cur is not None:
            if line.lower().startswith("relevant for:"):
                cur["tags"] = [t.strip().lower() for t in line.split(":", 1)[1].split(",") if t.strip()]
            elif line.startswith("- "):
                cur["bullets"].append(line[2:].strip())
    return [s for s in out if s["bullets"] and not s["title"].upper().startswith("DO NOT")]


def pick(text, job_text, n_sections=2, n_bullets=2):
    job_text = job_text.lower()
    scored = []
    for s in sections(text):
        sc = sum(1 for t in s["tags"] if t in job_text or any(w in job_text for w in t.split()[:1] if len(w) > 3))
        scored.append((sc, s))
    scored.sort(key=lambda x: -x[0])
    chosen = [s for _, s in scored[:n_sections]]
    return [b for s in chosen for b in s["bullets"][:n_bullets]]


NUM = re.compile(r"\d[\d,\.]*")


def numbers_ok(body, allowed_text):
    """Every number in the email must appear in the profile or the allowed contact text."""
    clean = lambda n: n.rstrip(".,")
    allowed = {clean(n) for n in NUM.findall(allowed_text)}
    return all(clean(n) in allowed for n in NUM.findall(body))
