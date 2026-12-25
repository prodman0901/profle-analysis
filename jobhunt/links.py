"""Verify links pasted into the `links` tab (url column) and add them to roles."""
import datetime
from . import store, verify, roles


def run():
    rows = store.LINKS.rows()
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    new_roles = []
    for r in rows:
        if r.get("check_status"):
            continue
        v = verify.check(r["url"])
        r["check_status"] = v["verified_status"]
        if v["verified_status"] != "closed":
            new_roles.append({"found_at_utc": now, "source": "manual link", "role": "", "company": "", "location": "",
                              "experience": v["experience"], "fit_score": roles.score({"title": "", "description": ""}),
                              "verified_status": v["verified_status"], "posted_text": v["posted_text"],
                              "contact": v["contact"], "apply_url": r["url"], "status": "To do: review"})
    if rows:
        store.LINKS.save_all(rows)
    return store.ROLES.append(new_roles, key="apply_url")
