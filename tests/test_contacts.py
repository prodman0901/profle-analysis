from jobhunt import contacts as C


def test_site_emails_keeps_only_same_domain_hiring(monkeypatch):
    html = "write careers@acme.com or info@acme.com or hr [at] acme [dot] com or careers@other.com or me@gmail.com"
    monkeypatch.setattr(C, "_get", lambda u, timeout=6: html)
    assert C.site_emails("acme.com") == ["careers@acme.com", "hr@acme.com"]


def test_guess_domain_needs_name_on_page(monkeypatch):
    monkeypatch.setattr(C, "_get", lambda u, timeout=6: "<title>Acme Insurance</title>" if "acmeinsurance.com" in u else "")
    assert C.guess_domain("Acme Insurance Pvt Ltd") == "acmeinsurance.com"
    monkeypatch.setattr(C, "_get", lambda u, timeout=6: "unrelated page")
    assert C.guess_domain("Acme Insurance") == ""


def test_skip_agencies():
    assert C.SKIP.search("ABC Staffing Solutions") and C.SKIP.search("Confidential")


def test_guess_order_skips_tried_and_blocked():
    assert C.next_guess("acme.com", [], set()) == "careers@acme.com"
    assert C.next_guess("acme.com", ["careers@acme.com"], set()) == "hr@acme.com"
    assert C.next_guess("acme.com", [], {"careers@acme.com"}) == "hr@acme.com"
    assert C.next_guess("acme.com", ["careers@acme.com", "hr@acme.com", "recruitment@acme.com", "jobs@acme.com", "talent@acme.com", "hiring@acme.com"], set()) == ""


def test_enrich_guesses_with_cap_and_mx(monkeypatch):
    rows = [{"company": f"Co{i}", "fit_score": "70", "contact": "", "verified_status": "open", "apply_url": "u", "jd": "x"} for i in range(3)]
    cache = [{"company": f"Co{i}", "domain": f"co{i}.com", "emails": "", "checked": "2026-01-01", "guessed": "", "guessed_on": ""} for i in range(3)]
    saved = {}
    monkeypatch.setattr(C.store.ROLES, "rows", lambda: rows)
    monkeypatch.setattr(C.store.ROLES, "save_all", lambda r: saved.setdefault("roles", r))
    monkeypatch.setattr(C.TAB, "rows", lambda: cache)
    monkeypatch.setattr(C.TAB, "save_all", lambda r: saved.setdefault("tab", r))
    monkeypatch.setattr(C.store.SUPPRESS, "rows", lambda: [])
    monkeypatch.setattr(C, "lookup", lambda names: {})
    monkeypatch.setattr(C, "has_mx", lambda d: d != "co2.com")
    monkeypatch.setattr(C, "GUESS_PER_DAY", 1)
    C.enrich(50)
    assert [r["contact"] for r in rows] == ["careers@co0.com", "", ""]      # cap of 1; co2 has no mail servers anyway
