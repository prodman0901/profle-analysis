"""Entry point: python -m jobhunt.main find. Logs counts only (repo is public)."""
import datetime
import sys
from . import sources, roles, verify, store

VERIFY_TOP = 40


def find():
    raw, counts = [], {}
    for fn in sources.ALL:
        try:
            got = fn()
        except Exception:
            got = []
        counts[fn.__name__] = len(got)
        raw.extend(got)
    seen, kept = set(), []
    for j in raw:
        key = j["url"] or (j["title"], j["company"])
        if key in seen or not j["url"]:
            continue
        seen.add(key)
        if roles.keep(j):
            j["fit_score"] = roles.score(j)
            kept.append(j)
    kept.sort(key=lambda j: j["fit_score"], reverse=True)
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    rows = []
    for i, j in enumerate(kept):
        v = verify.check(j["url"]) if i < VERIFY_TOP else {"verified_status": "not checked", "experience": "", "posted_text": ""}
        if v["verified_status"] == "closed":
            continue
        rows.append({"found_at_utc": now, "source": j["source"], "role": j["title"], "company": j["company"],
                     "location": j["location"], "experience": v["experience"], "fit_score": j["fit_score"],
                     "verified_status": v["verified_status"], "posted_text": v["posted_text"],
                     "apply_url": j["url"], "status": "To do: review"})
    added, where = store.write(rows)
    print(f"sources={counts} raw={len(raw)} kept={len(kept)} written={added} to={where}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "find":
        find()
    else:
        print("usage: python -m jobhunt.main find")
