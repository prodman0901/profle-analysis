import datetime
from . import store


def log(kind, details):
    now = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    store.RUNLOG.append([{"run_at_utc": now, "kind": kind, "details": details}])
