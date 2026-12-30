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
