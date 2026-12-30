from jobhunt import emailcheck as E


def test_check(monkeypatch):
    monkeypatch.setattr(E, "_domain_ok", lambda d: d != "nomail.in")
    E._cache.clear()
    assert E.check("hr@acme.com") == (True, "")
    assert not E.check("hr@@acme.com")[0] and not E.check("acme.com")[0] and not E.check("")[0]
    assert not E.check("noreply@acme.com")[0] and not E.check("no-reply@acme.com")[0]
    assert not E.check("logo@2x.png")[0] and not E.check("a@example.com")[0]
    assert E.check("hr@nomail.in") == (False, "domain has no mail server")
    assert not E.check("x@mailinator.com")[0]


def test_send_blocks_invalid_and_guessed(monkeypatch):
    import datetime
    from jobhunt import send as S, contacts as C, store
    monkeypatch.setenv("MY_PHONE", "9876543210")
    monkeypatch.setattr(S, "in_window", lambda now: True)
    monkeypatch.setattr(S, "dry_run", lambda: False)
    monkeypatch.setattr(E, "_domain_ok", lambda d: d != "nomail.in")
    E._cache.clear()
    base = {"subject": "s", "body": "call 9876543210", "status": "queued", "sent_at": "", "followups_sent": "0", "last_followup_at": "", "message_id": ""}
    rows = [dict(base, to_email=a) for a in ("hr@nomail.in", "careers@guess.com", "noreply@ok.com")]
    saved = {}
    monkeypatch.setattr(store.SENT, "rows", lambda: rows)
    monkeypatch.setattr(store.SENT, "save_all", lambda r: saved.setdefault("rows", r))
    monkeypatch.setattr(store.SUPPRESS, "rows", lambda: [])
    monkeypatch.setattr(C, "guessed_set", lambda: {"careers@guess.com"})
    S.run()
    assert [r["status"] for r in rows] == ["invalid_email", "guessed_address", "invalid_email"]
    assert "rows" in saved


class FakeSMTP:
    plan = {}

    def __init__(self, host, port, timeout=10):
        pass

    def ehlo_or_helo_if_needed(self): pass
    def mail(self, s): return 250, b"ok"
    def rset(self): return 250, b"ok"
    def quit(self): pass

    def rcpt(self, a):
        local = a.split("@")[0]
        return FakeSMTP.plan.get(local) or FakeSMTP.plan["*"]


def test_probe(monkeypatch):
    monkeypatch.setattr(E.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(E, "_mx_hosts", lambda d: ["mx." + d])
    E._probe_cache.clear()
    FakeSMTP.plan = {"hr": (250, b"ok"), "*": (550, b"5.1.1 user unknown")}
    assert E.probe("hr@acme.com") == "valid"                    # real accepted, made-up refused
    FakeSMTP.plan = {"*": (250, b"ok")}
    assert E.probe("hr@catchall.com") == "risky"                # accepts everything
    FakeSMTP.plan = {"*": (550, b"5.1.1 The email account does not exist")}
    assert E.probe("hr@dead.com") == "invalid"
    FakeSMTP.plan = {"*": (550, b"5.7.1 blocked by policy")}
    assert E.probe("hr@policy.com") == "risky"                  # refusal not about the mailbox: do not drop
    FakeSMTP.plan = {"*": (451, b"try later")}
    assert E.probe("hr@later.com") == "risky"
