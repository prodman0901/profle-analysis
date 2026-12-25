from jobhunt import replies as R


def c(body, subj="Re: Application", sender="hr@co.com"):
    return R.classify(sender, subj, body)


def test_opt_out_wins():
    assert c("Please remove me from your list and stop emailing.")[0] == "opt_out"


def test_soft_no_and_auto_reply():
    assert c("We have no current openings, will keep your CV on file.")[0] == "no_roles_now"
    assert c("", subj="Automatic reply: out of office")[0] == "auto_reply"
    assert c("hello", sender="no-reply@co.com")[0] == "auto_reply"


def test_sensitive_goes_to_human():
    intent, tags = c("What is your current CTC and notice period?")
    assert tags and R.decide(intent, tags, "send") == "escalate"
    intent, tags = c("Can we do a call tomorrow at 4pm?")
    assert R.decide(intent, tags, "send") == "escalate"


def test_routine_replies_and_modes():
    intent, tags = c("Please send your updated resume again.")
    assert intent == "send_resume_again" and R.decide(intent, tags, "send") == "reply"
    assert R.decide(intent, tags, "draft") == "draft"
    intent, tags = c("Are you still interested in this role?")
    assert intent == "confirm_interest"
    assert R.decide("other", [], "send") == "escalate"


def test_quoted_history_ignored():
    body = "Thanks, noted.\n\nOn Mon, 1 Jan 2026 at 10:00, Me wrote:\n> please unsubscribe me"
    assert c(body)[0] == "ack"


def test_reply_text_has_phone():
    t = R.reply_text("confirm_interest", "Priya", "Cluster Head", "+91 98765 43210", "A B")
    assert "+91 98765 43210" in t and t.startswith("Hi Priya")
