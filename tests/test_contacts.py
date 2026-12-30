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





def test_guessing_is_gone():
    assert not hasattr(C, "next_guess") and not hasattr(C, "GUESS_LOCALS")
