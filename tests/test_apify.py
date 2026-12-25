import datetime
from jobhunt import apify_budget as ab, sources


def test_budget_math():
    rows = [{"date_ist": "2026-12-25", "usd": "0.40"}, {"date_ist": "2026-12-25", "usd": "0.30"},
            {"date_ist": "2026-12-24", "usd": "5"}]
    assert abs(ab.spent_today(rows, "2026-12-25") - 0.70) < 1e-9
    assert abs(ab.remaining(rows, "2026-12-25", cap=1.0) - 0.30) < 1e-9
    assert ab.remaining(rows, "2026-12-25", cap=0.5) == 0.0


class Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d


def test_cap_stops_runs_and_records_spend(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APIFY_TOKEN", "t")
    monkeypatch.setenv("APIFY_POST_QUERIES", "5")
    monkeypatch.setattr(ab, "DAILY_USD", 0.50)
    calls = {"runs": 0}

    def post(url, **kw):
        if url.endswith("/abort"):
            return Resp({})
        calls["runs"] += 1
        return Resp({"data": {"id": f"r{calls['runs']}", "status": "SUCCEEDED", "usageTotalUsd": 0.20,
                              "defaultDatasetId": "d"}})

    def get(url, **kw):
        if "/datasets/" in url:
            return Resp([{"content": "Hiring Cluster Head insurance Nagpur 10 years hr@x.com",
                          "linkedinUrl": f"https://linkedin.com/posts/{calls['runs']}"}])
        return Resp({"data": {"id": "r", "status": "SUCCEEDED", "usageTotalUsd": 0.20, "defaultDatasetId": "d"}})

    monkeypatch.setattr(sources.requests, "post", post)
    monkeypatch.setattr(sources.requests, "get", get)
    out = sources.apify_posts()
    # cap 0.50, each run costs 0.20: runs at 0.50, 0.30, 0.10 remaining -> 3rd allowed (>=0.03), then 0 left -> stop
    assert calls["runs"] == 3
    assert len(out) == 3 and out[0]["contact"] == "hr@x.com"
    rows = ab.TAB.rows()
    assert len(rows) == 3 and abs(ab.spent_today(rows, ab.today_ist()) - 0.60) < 1e-9
    # next call same day: nothing left, no runs
    assert sources.apify_posts() == [] and calls["runs"] == 3


def test_no_token_no_spend(monkeypatch):
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    assert sources.apify_posts() == []
