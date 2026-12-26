from datetime import datetime, timedelta, timezone
from jobhunt import watchdog as W

NOW = datetime(2026, 1, 5, 15, 0, tzinfo=W.IST)
iso = lambda m: (NOW - timedelta(minutes=m)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
run = lambda st, con, m: {"status": st, "conclusion": con, "created_at": iso(m)}


def test_decide():
    assert W.decide([run("completed", "success", 50)], NOW) == "ok"
    assert W.decide([run("in_progress", None, 5)], NOW) == "ok"
    assert W.decide([], NOW) == "dispatch"
    assert W.decide([run("completed", "failure", 5)], NOW) == "wait"
    assert W.decide([run("completed", "failure", 60)], NOW) == "dispatch"
    assert W.decide([run("completed", "failure", 60)] * 4, NOW) == "giveup"
