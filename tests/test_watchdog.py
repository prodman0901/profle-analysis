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


def test_alert_email_lists_lines_only(monkeypatch):
    sent = []

    class S:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def login(self, u, p): pass
        def send_message(self, m): sent.append(m)
    import smtplib
    monkeypatch.setattr(smtplib, "SMTP_SSL", S)
    monkeypatch.setenv("SMTP_USER", "me@example.com"); monkeypatch.setenv("SMTP_APP_PASSWORD", "x"); monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    W.ALERTS.clear(); W.alert("find.yml: had not run on time, restarted automatically")
    W.send_alerts(NOW)
    assert len(sent) == 1 and "restarted automatically" in sent[0].get_content() and sent[0]["To"] == "me@example.com"
    W.ALERTS.clear(); sent.clear(); W.send_alerts(NOW)
    assert not sent
