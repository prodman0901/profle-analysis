"""Daily Apify spend cap. Spend is recorded in the `apify_spend` tab; all runs in an IST day share the cap."""
import datetime
import os
from . import store

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
COLS = ["date_ist", "time_utc", "usd", "label"]
TAB = store.Tab("apify_spend", COLS)
DAILY_USD = float(os.getenv("APIFY_DAILY_USD") or "1.00")
FALLBACK_USD = float(os.getenv("APIFY_FALLBACK_USD") or "0.05")   # charged to the cap when Apify reports no usage


def today_ist(now=None):
    return (now or datetime.datetime.now(IST)).astimezone(IST).strftime("%Y-%m-%d")


def spent_today(rows, today):
    total = 0.0
    for r in rows:
        if str(r.get("date_ist")) == today:
            try:
                total += float(r.get("usd") or 0)
            except ValueError:
                pass
    return total


def remaining(rows, today, cap=None):
    return max(0.0, (DAILY_USD if cap is None else cap) - spent_today(rows, today))


def record(usd, label):
    now = datetime.datetime.now(datetime.timezone.utc)
    TAB.append([{"date_ist": today_ist(), "time_utc": now.strftime("%H:%M"), "usd": round(float(usd), 4), "label": label}])
