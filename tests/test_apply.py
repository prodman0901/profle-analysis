from jobhunt import apply as A


def test_target_prefers_employer_link_over_boards():
    assert A.target({"apply_url": "https://www.linkedin.com/jobs/1", "jd": "Apply: https://careers.acme.com/job/9."}) == "https://careers.acme.com/job/9"
    assert A.target({"apply_url": "https://www.naukri.com/x", "jd": "no link"}) == ""
    assert A.target({"apply_url": "https://acme.com/careers/1", "jd": ""}) == "https://acme.com/careers/1"


def test_field_mapping():
    assert A.key_for("Mobile number") == "phone" and A.key_for("E-mail address") == "email"
    assert A.key_for("Full name") == "name" and A.key_for("Why do you want this job?") == ""
