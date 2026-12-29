import os
"""Entry point: python -m jobhunt.main find. Logs counts only (repo is public)."""
import datetime
import sys
from . import sources, roles, verify, store, draft, links, send, inbox, replies, runlog, contacts

VERIFY_TOP = int(os.getenv("VERIFY_TOP") or "300")   # job pages opened per run: confirms the role is open and reads any recruiter email on the page


def find():
    raw, counts = [], {}
    want = (os.getenv("SOURCES") or "all").strip().lower()   # default: every source (portals, jobspy, career pages, LinkedIn posts); set SOURCES to a comma list to narrow
    for fn in sources.ALL:
        if want != "all" and fn.__name__ not in [w.strip() for w in want.split(",")]:
            continue
        try:
            got = fn()
        except Exception as e:
            sources.ERR[f"{fn.__name__}:crash:{type(e).__name__}"] += 1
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
    from concurrent.futures import ThreadPoolExecutor
    to_check = [j for j in kept[:VERIFY_TOP] if j["source"] not in roles.POST_SOURCES]
    with ThreadPoolExecutor(8) as ex:
        checked = dict(zip((j["url"] for j in to_check), ex.map(lambda j: verify.check(j["url"]), to_check)))
    for i, j in enumerate(kept):
        if j["source"] in roles.POST_SOURCES:
            v = {"verified_status": "lead (login wall)", "experience": "", "posted_text": j.get("posted", "")[:40],
                 "contact": j.get("contact", "")}
        elif j["url"] in checked:
            v = checked[j["url"]]
        else:
            v = {"verified_status": "not checked", "experience": "", "posted_text": "", "contact": ""}
        if v["verified_status"] == "closed":
            continue
        rows.append({"found_at_utc": now, "source": j["source"], "role": j["title"], "company": j["company"], "author": j.get("author", ""),
                     "location": j["location"], "experience": v["experience"], "fit_score": j["fit_score"],
                     "verified_status": v["verified_status"], "posted_text": v["posted_text"], "contact": v["contact"],
                     "apply_url": j["url"], "status": "To do: review",
                     "jd": ((j.get("description") or "") or v.get("page_text", ""))[:2500]})
    added, where = store.write(rows)
    n_links = links.run()
    try:
        all_rows = contacts.enrich(draft.MIN_SCORE)       # fill contact emails from company sites (cached)
    except Exception as e:
        sources.ERR[f"contacts:crash:{type(e).__name__}"] += 1
        all_rows = rows
    n_drafts = draft.queue(all_rows)
    summary = f"raw={len(raw)} kept={len(kept)} new={added} links={n_links} drafts={n_drafts} sources={counts} errors={dict(sources.ERR)}"
    runlog.log("find", summary)
    print(summary + f" to={where}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "find":
        find()
    elif cmd == "send":
        inbox.run()
        replies.run()
        send.run()
    elif cmd == "contacts":
        rows_all = contacts.enrich(draft.MIN_SCORE)
        print(f"contacts: drafts queued={draft.queue(rows_all)}")
    elif cmd == "apply":
        from . import apply
        apply.run()
    elif cmd == "replies":
        replies.run()
    elif cmd == "inbox":
        inbox.run()
    else:
        print("usage: python -m jobhunt.main find|send|inbox")
