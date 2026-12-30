"""Checks an address before anything is queued or sent: well-formed, a real mail domain (MX record or A record),
not a no-reply/placeholder address, not a known throwaway domain. Results are cached for the run.
It cannot prove a mailbox exists (that needs an SMTP probe, which mail servers block), so bounces are still tracked by inbox.py."""
import re

SYNTAX = re.compile(r"^[a-z0-9][a-z0-9._%+\-]{0,63}@([a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
BAD_LOCAL = re.compile(r"^(no-?reply|do-?not-?reply|donotreply|mailer-daemon|postmaster|abuse|test|example|admin@example|user|name|email|yourname|your-?email|xxx+)$")
BAD_DOMAIN = re.compile(r"(^|\.)(example|test|invalid|localhost|domain|email|sentry|wixpress|mailinator|guerrillamail|10minutemail|tempmail|yopmail)(\.|$)")
FILE_EXT = re.compile(r"\.(png|jpe?g|gif|svg|webp|css|js|pdf)$")
_cache = {}


def _domain_ok(domain):
    try:
        import dns.resolver
    except Exception:
        return True                          # no resolver installed: do not block everything
    for kind in ("MX", "A"):
        try:
            if list(dns.resolver.resolve(domain, kind, lifetime=6)):
                return True
        except Exception:
            continue
    return False


def check(addr):
    """-> (ok, reason)."""
    a = (addr or "").strip().lower()
    if a in _cache:
        return _cache[a]
    if not SYNTAX.match(a) or FILE_EXT.search(a):
        res = (False, "bad format")
    else:
        local, domain = a.rsplit("@", 1)
        if BAD_LOCAL.match(local) or BAD_DOMAIN.search(domain):
            res = (False, "placeholder or no-reply address")
        elif not _domain_ok(domain):
            res = (False, "domain has no mail server")
        else:
            res = (True, "")
    _cache[a] = res
    return res
