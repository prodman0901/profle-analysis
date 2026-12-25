from jobhunt import roles, verify


def test_title_filter():
    assert roles.title_ok("Cluster Head - Nagpur")
    assert roles.title_ok("Regional Sales Manager")
    assert not roles.title_ok("Sales Executive")
    assert not roles.title_ok("Software Engineer")
    assert not roles.title_ok("Associate Regional Manager")


def test_experience():
    assert roles.parse_experience("5-10 years") == (5, 10)
    assert roles.parse_experience("8+ years") == (8, None)
    assert not roles.experience_ok("2-6 years")
    assert not roles.experience_ok("0-3 years") 
    assert roles.experience_ok("10-15 years")
    assert roles.experience_ok("no experience stated")


def test_india_and_score():
    assert not roles.india_ok("Dubai, UAE")
    assert roles.india_ok("Nagpur, Maharashtra")
    nag = roles.score({"title": "Cluster Head", "location": "Nagpur", "description": "insurance agency team 8+ years"})
    far = roles.score({"title": "Cluster Head", "location": "Delhi", "description": "insurance agency team 8+ years"})
    assert nag > far


def test_verify_classify():
    assert verify.classify(404, "") == "closed"
    assert verify.classify(403, "") == "blocked"
    assert verify.classify(200, "This job has expired " + "x" * 400) == "closed"
    assert verify.classify(200, "Apply now " * 60) == "open"


def test_post_keep():
    ok = {"source": "apify-post", "title": "We are hiring!", "location": "",
          "description": "We're hiring a Cluster Head for insurance in Nagpur. 8-12 years. Mail hr@x.com"}
    assert roles.keep(ok)
    junior = dict(ok, description="Hiring interns for regional sales")
    assert not roles.keep(junior)
    low = dict(ok, description="Cluster Head needed, 1-3 years experience")
    assert not roles.keep(low)
    abroad = dict(ok, description="Regional manager role in Dubai, UAE. 10 years")
    assert not roles.keep(abroad)
