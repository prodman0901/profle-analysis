"""Self-chaining engine: one GitHub Actions job that stays alive for ~5 hours and runs every step on its own clock, then starts
the next copy of itself. It does not depend on GitHub's cron (which skips runs) or on any Claude session.
Cadence: inbox + replies + send every SEND_EVERY min, contacts every CONTACTS_EVERY min, find and apply once they are
FIND_EVERY_H / APPLY_EVERY_H hours old (remembered in the sheet's run_log, so a new chain never repeats a recent run).
Each step runs as its own process with a time limit, so one crash or hang cannot stop the loop."""
import datetime
import os
import subprocess
import sys
import time
from . import store, runlog

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
LIFETIME_MIN = int(os.getenv("ENGINE_MINUTES") or "315")
SEND_EVERY = int(os.getenv("SEND_EVERY_MIN") or "20")
CONTACTS_EVERY = int(os.getenv("CONTACTS_EVERY_MIN") or "60")
FIND_EVERY_H = float(os.getenv("FIND_EVERY_H") or "7")
APPLY_EVERY_H = float(os.getenv("APPLY_EVERY_H") or "7")
# step -> (command, time limit in minutes)
STEPS = {"send": ("send", 25), "contacts": ("contacts", 35), "find": ("find", 55), "apply": ("apply", 40)}


def last_run(kind, rows):
    """Newest run_log time (UTC) for this kind, or None."""
    ts = [r["run_at_utc"] for r in rows if r.get("kind") == kind and r.get("run_at_utc")]
    return datetime.datetime.strptime(max(ts), "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc) if ts else None


def due(now, state, runlog_rows):
    """-> ordered list of step names to run now. `state` holds in-memory last-run times (UTC) for send/contacts."""
    out = []
    if (now - state.get("send", datetime.datetime.min.replace(tzinfo=datetime.timezone.utc))).total_seconds() >= SEND_EVERY * 60:
        out.append("send")
    if (now - state.get("contacts", datetime.datetime.min.replace(tzinfo=datetime.timezone.utc))).total_seconds() >= CONTACTS_EVERY * 60:
        out.append("contacts")
    ist_hour = now.astimezone(IST).hour
    if 7 <= ist_hour < 22:                                   # searching and applying only in daytime India hours
        for kind, hrs in (("find", FIND_EVERY_H), ("apply", APPLY_EVERY_H)):
            t = last_run(kind, runlog_rows)
            if t is None or (now - t).total_seconds() >= hrs * 3600:
                out.append(kind)
    return out


def run_step(name):
    cmd, limit = STEPS[name]
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable, "-m", "jobhunt.main", cmd], timeout=limit * 60)
        ok = r.returncode == 0
    except subprocess.TimeoutExpired:
        ok = False
        print(f"engine: {name} timed out after {limit} min")
    print(f"engine: {name} {'ok' if ok else 'FAILED'} in {int(time.time() - t0)}s", flush=True)
    return ok


BEAT_EVERY_MIN = int(os.getenv("HEARTBEAT_MIN") or "30")


def beat(msg):
    """One line saying the engine is alive: a run_log row (visible in the sheet) and a workflow annotation (visible in the run page)."""
    print(f"::notice title=engine heartbeat::{msg}", flush=True)
    try:
        runlog.log("engine", msg)
    except Exception as e:
        print(f"engine: heartbeat could not be written ({type(e).__name__})")


def main():
    start = time.time()
    end = start + LIFETIME_MIN * 60
    state, failures, ran, last_beat = {}, 0, {}, 0.0
    print(f"engine: started, lives {LIFETIME_MIN} min", flush=True)
    beat(f"started, lives {LIFETIME_MIN} min")
    while time.time() < end:
        now = datetime.datetime.now(datetime.timezone.utc)
        try:
            rows = store.RUNLOG.rows()
        except Exception as e:
            print(f"engine: could not read run_log ({type(e).__name__})")
            rows = []
        for name in due(now, state, rows):
            if name in ("find", "apply") and time.time() + STEPS[name][1] * 60 > end + 600:
                continue                                       # not enough life left; the next chain run will do it
            if name in ("find", "apply"):
                state[name] = now
            ok = run_step(name)
            now2 = datetime.datetime.now(datetime.timezone.utc)
            if name in ("send", "contacts"):
                state[name] = now2
            failures += 0 if ok else 1
            ran[name] = ran.get(name, 0) + 1
            if not ok:
                ran[name + "_failed"] = ran.get(name + "_failed", 0) + 1
        if time.time() - last_beat >= BEAT_EVERY_MIN * 60:
            last_beat = time.time()
            beat(f"alive {int((time.time() - start) / 60)} min; steps run {ran or 'none yet'}; failed {failures}")
        time.sleep(60)
    print(f"engine: finished, {failures} failed step(s)")
    beat(f"finished after {LIFETIME_MIN} min; steps run {ran}; failed {failures}; next engine starting")
    sys.exit(1 if failures >= 6 else 0)        # a mostly-failing engine shows as a failed run (the watchdog then alerts)


if __name__ == "__main__":
    main()
