from jobhunt import resume

B = lambda t, tags=(), al=(): {"text": t, "tags": list(tags), "aliases": list(al)}
DATA = {
    "name": "A B", "headline_title": "Manager", "headline_mid_default": "Sales Leader", "headline_tail": "Top Performer",
    "headline_variants": [{"text": "Sales Leader", "tags": ["sales"]}, {"text": "Agency Builder", "tags": ["agency"]}],
    "contact": {"email": "a@b.c", "phone": "+91 98765 43210", "city_short": "X, MH", "city_long": "X, Maharashtra",
                "dob": "DOB: 1", "nationality": "Indian", "status": "Single", "languages": "English"},
    "stats": [["10+", "Yrs"], ["2x", "Award"], ["50+", "Team"], ["3x", "Promo"]],
    "summary_fixed": 1,
    "summary": [B("Lead sales **leader**."), B("Built **agency** networks.", ["agency"]), B("Hit **targets**.", ["target"])],
    "skills": [{"label": "Sales", "tags": ["sales"], "aliases": []},
               {"label": "Agency Channel Management", "tags": ["agency"], "aliases": ["Agency Development"]}],
    "products": [{"label": "Term", "tags": ["term"], "aliases": []}],
    "awards": ["**2x** Award"],
    "experience": [{"title": "Manager", "company": "Co", "dates": "2019 - Present", "bullets": [
        B("Hit **targets** every quarter.", ["target"]),
        B("Recruited and trained advisors across the region.", ["recruit"])]}],
    "education": [{"text": "MBA", "year": "2010"}],
}


def test_no_jd_leaves_content_untouched():
    t = resume.tailor(DATA, "")
    assert t == DATA


def test_jd_reorders_but_never_invents():
    jd = "We need someone to recruit advisors and build agency development."
    t = resume.tailor(DATA, jd)
    assert t["experience"][0]["bullets"][0]["text"].replace("**", "").startswith("Recruited")
    assert t["headline_mid"] == "Agency Builder"
    assert [s["label"] for s in t["skills"]][0] == "Agency Development"      # curated alias used by the JD
    before = " ".join(b["text"].replace("**", "") for j in DATA["experience"] for b in j["bullets"])
    after = " ".join(b["text"].replace("**", "") for j in t["experience"] for b in j["bullets"])
    assert sorted(before.split()) == sorted(after.split())                   # same words, only order/bold differ


def test_bold_whole_words_only():
    t = resume.tailor(DATA, "recruit advisors")
    txt = t["experience"][0]["bullets"][0]["text"]
    assert "**Recruited**" in txt and "**Recruit**ed" not in txt


def test_render_is_pdf_and_wrap_justify():
    pdf = resume.render(resume.tailor(DATA, "recruit"))
    assert pdf[:4] == b"%PDF"
    lines = resume.wrap("word " * 80, 200, 7.5)
    assert len(lines) > 3 and all(sum(len(t) for t, _ in l) > 0 for l in lines)
