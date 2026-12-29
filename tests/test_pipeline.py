import datetime
import os
from jobhunt import inbox, profile, send, draft

PROF = """# x
## KOTAK - Assistant Branch Manager
Relevant for: branch, agency, recruitment, team, regional
- 2x MDRT achiever.
- Recruited and mentored 500+ financial consultants.
## HDFC - Relationship Manager
Relevant for: individual sales, cross-sell
- Managed insurance sales over an 8-year tenure.
## DO NOT CLAIM
- premium
"""


def test_profile_pick_and_numbers():
    sec = profile.sections(PROF)
    assert [s["title"] for s in sec][0].startswith("KOTAK") and len(sec) == 2
    b = profile.pick(PROF, "Cluster Head agency recruitment team")
    assert any("500+" in x for x in b)
    assert profile.numbers_ok("2x MDRT and 500+ FCs", PROF)
    assert not profile.numbers_ok("grew premium 300 percent", PROF)


def test_draft_guard(monkeypatch):
    monkeypatch.setenv("MY_NAME", "A B")
    monkeypatch.setenv("MY_PHONE", "+91 98765 43210")
    d = draft.build({"role": "Cluster Head", "company": "X"}, PROF, "Priya", "Hiring Cluster Head insurance Nagpur, build agency team")
    assert d and "500+" in d["body"] and "won't follow up" in d["body"]
    assert "+91 98765 43210" in d["body"] and d["body"].startswith("Hi Priya,")
    assert d["subject"] == "Application: Cluster Head | A B"
    assert draft.build({"role": "Cluster Head"}, "no sections here") is None
    monkeypatch.delenv("MY_PHONE")
    assert draft.build({"role": "Cluster Head", "company": "X"}, PROF) is None   # no phone, no email


def test_send_requires_phone(monkeypatch):
    monkeypatch.setenv("MY_PHONE", "+91 98765 43210")
    assert send.has_phone("call 098765-43210 today")
    assert not send.has_phone("no number here")
    monkeypatch.delenv("MY_PHONE")
    assert not send.has_phone("98765 43210")


def test_role_and_name_helpers():
    assert draft.guess_role("We're hiring!", "Looking for a Regional Sales Manager for Nagpur") == "Regional Sales Manager"
    assert draft.first_name("Priyanka Poojari (HR)") == "Priyanka"
    assert draft.first_name("") == ""


def test_inbox_classify():
    known = {"hr@x.com"}
    assert inbox.classify("Mail Delivery <mailer-daemon@g.com>", "Undeliverable", "failed: hr@x.com", known) == ("hr@x.com", "bounced")
    assert inbox.classify("HR <hr@x.com>", "Re: role", "please remove me from list", known) == ("hr@x.com", "opted_out")
    assert inbox.classify("HR <hr@x.com>", "Re: role", "Let's talk Tuesday", known) == ("hr@x.com", "replied")
    assert inbox.classify("HR <hr@x.com>", "Automatic reply", "away", known) is None
    assert inbox.classify("other <o@y.com>", "hi", "hi", known) is None


def test_send_rules():
    ist = send.IST
    mon = datetime.datetime(2026, 12, 28, 10, 0, tzinfo=ist)
    sat = datetime.datetime(2026, 12, 26, 10, 0, tzinfo=ist)
    night = datetime.datetime(2026, 12, 28, 23, 0, tzinfo=ist)
    assert send.in_window(mon) and not send.in_window(sat) and not send.in_window(night)
    assert send.ramp_cap(None, mon) == 30
    assert send.ramp_cap(mon - datetime.timedelta(days=2), mon) == min(50, send.DAILY_MAX)
    sent = (mon - datetime.timedelta(days=2)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")
    row = {"status": "sent", "sent_at": sent, "followups_sent": "0"}
    assert send.due_followup(row, mon)
    row["followups_sent"] = "1"
    assert not send.due_followup(row, mon)
    assert not send.dry_run() and not send.approval_required()   # live by default


def test_internal_notes_never_reach_email(monkeypatch):
    monkeypatch.setenv("MY_NAME", "A B")
    monkeypatch.setenv("MY_PHONE", "+91 98765 43210")
    prof = PROF.replace("- 2x MDRT achiever.", "- 3 promotions in 4 years. (Dates not in resume: do not state them.)\n- 2x MDRT achiever.")
    d = draft.build({"role": "Cluster Head"}, prof, "", "agency team sales leadership")
    assert d and "do not" not in d["body"].lower() and "not in resume" not in d["body"].lower()
    assert ".." not in d["body"]


def test_job_tolerates_nan():
    from jobhunt import sources
    j = sources._job("x", float("nan"), None, float("nan"), "http://a", float("nan"), float("nan"))
    assert j["title"] == "" and j["description"] == "" and j["url"] == "http://a"
