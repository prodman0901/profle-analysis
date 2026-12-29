"""Watchdog (port of ResearchL's, hourly). Makes sure the scheduled jobs really ran: GitHub's cron is layer one, this is layer two.
Starts whatever is missing or failed (max WATCHDOG_MAX_RETRIES failed attempts per workflow per IST day) and re-enables any
workflow GitHub switched off for inactivity. Needs GH_TOKEN (actions: write) and GITHUB_REPOSITORY. Times are IST."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
LIVE = ("queued", "in_progress", "waiting", "requested", "pending")
BAD = ("failure", "cancelled", "timed_out", "startup_failure")
MAX_RETRIES = int(os.getenv("WATCHDOG_MAX_RETRIES") or "4")


def api(path, method="GET", data=None):
    req = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}", method=method,
                                 data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        print(f"[warn] {method} {path}: {e.code}")
        return None


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def runs_since(wf, since):
    q = urllib.parse.quote(">=" + since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return (api(f"actions/workflows/{wf}/runs?per_page=50&created={q}") or {}).get("workflow_runs", [])


def decide(runs, now, max_retries=MAX_RETRIES, min_gap_min=20):
    """-> 'ok' | 'giveup' | 'wait' | 'dispatch'   (pure, so it can be tested)"""
    if any(r["status"] in LIVE or r["conclusion"] == "success" for r in runs):
        return "ok"
    if len([r for r in runs if r["status"] == "completed" and r["conclusion"] in BAD]) >= max_retries:
        return "giveup"
    if runs and now - ts(max(r["created_at"] for r in runs)).astimezone(IST) < timedelta(minutes=min_gap_min):
        return "wait"
    return "dispatch"


ALERTS = []


def alert(line):
    ALERTS.append(line)


def send_alerts(now):
    """One email per watchdog run, to the mailbox itself, listing what went wrong. No personal data, only workflow names and run links."""
    user, pw = os.getenv("SMTP_USER"), os.getenv("SMTP_APP_PASSWORD")
    if not (ALERTS and user and pw):
        return
    import smtplib
    from email.message import EmailMessage
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = user, user, "Job-hunt alert: " + ALERTS[0][:60]
    m.set_content("The job-hunt automation needs a look.\n\n" + "\n".join("- " + a for a in ALERTS)
                  + f"\n\nChecked {now.strftime('%d %b %H:%M')} IST. The watchdog has already tried to restart what it could. "
                  "Logs: https://github.com/" + os.environ["GITHUB_REPOSITORY"] + "/actions\n")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as sm:
            sm.login(user, pw)
            sm.send_message(m)
    except Exception as e:
        print(f"[warn] alert email failed: {type(e).__name__}")


def recent_failures(now, minutes=75):
    """Any failed run of the main jobs in the last ~hour (one hourly watchdog pass sees each failure once)."""
    for wf in ("engine.yml", "find.yml", "send.yml", "apply.yml"):
        for r in runs_since(wf, now - timedelta(minutes=minutes)):
            if r["status"] == "completed" and r["conclusion"] in BAD:
                alert(f"{wf} run failed ({r['conclusion']}): {r['html_url']}")


def ensure_alive(wf, now, window_h=6, min_gap_min=10):
    """A run of `wf` must be queued or in progress (they live ~5h and chain themselves). Otherwise start one."""
    runs = runs_since(wf, now - timedelta(hours=window_h))
    if any(r["status"] in LIVE for r in runs):
        return f"{wf}: alive"
    if runs and now - ts(max(r["created_at"] for r in runs)).astimezone(IST) < timedelta(minutes=min_gap_min):
        return f"{wf}: just ended or started, waiting"
    r = api(f"actions/workflows/{wf}/dispatches", "POST", {"ref": "main"})
    alert(f"{wf}: not running, restarted automatically" + (" (restart refused by GitHub)" if r is None else ""))
    return f"{wf}: NOT RUNNING -> dispatched" + (" (dispatch refused)" if r is None else "")


def ensure(wf, since, due_after, now, min_gap_min=20):
    if now < due_after:
        return f"{wf}: not due yet"
    runs = runs_since(wf, since)
    d = decide(runs, now, min_gap_min=min_gap_min)
    if d == "ok":
        return f"{wf}: ok ({len(runs)} run(s) since {since.strftime('%H:%M')} IST)"
    if d == "giveup":
        if any(now - ts(r["created_at"]).astimezone(IST) < timedelta(minutes=75) for r in runs):
            alert(f"{wf}: still failing after {MAX_RETRIES} automatic restarts today; giving up until tomorrow")
        return f"{wf}: MISSING, too many failed attempts today, giving up until tomorrow (check Actions logs)"
    if d == "wait":
        return f"{wf}: last attempt is recent, waiting"
    r = api(f"actions/workflows/{wf}/dispatches", "POST", {"ref": "main"})
    alert(f"{wf}: had not run on time, restarted automatically" + (" (restart refused by GitHub)" if r is None else ""))
    return f"{wf}: MISSING or failed -> dispatched" + (" (dispatch refused)" if r is None else "")


def main():
    now = datetime.now(IST)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    at = lambda h, m=0: day + timedelta(hours=h, minutes=m)
    out = []
    # the engine (jobhunt/engine.py) owns all scheduling: make sure one is alive, else start one
    out.append(ensure_alive("engine.yml", now))
    for w in (api("actions/workflows") or {}).get("workflows", []):
        if w["path"].endswith(".yml") and w["state"] in ("active", "disabled_inactivity", "disabled_manually"):
            if w["state"] == "disabled_manually":
                continue                                               # switched off on purpose: leave it
            api(f"actions/workflows/{w['id']}/enable", "PUT")          # also resets the 60-day inactivity timer, itself included
            if w["state"] == "disabled_inactivity":
                out.append(f"{w['path']}: was disabled for inactivity -> re-enabled")
    recent_failures(now)
    send_alerts(now)
    print(f"watchdog {now.strftime('%d %b %H:%M')} IST")
    for o in out:
        print(" ", o)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write("\n".join(f"- {o}" for o in out) + "\n")


if __name__ == "__main__":
    main()
