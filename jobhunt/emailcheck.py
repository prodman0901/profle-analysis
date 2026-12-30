"""Checks an address before anything is queued or sent: well-formed, a real mail domain (MX record or A record),
not a no-reply/placeholder address, not a known throwaway domain. Results are cached for the run.
It cannot prove a mailbox exists (that needs an SMTP probe, which mail servers block), so bounces are still tracked by inbox.py."""
import os
import re
import secrets
import smtplib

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


NO_MAILBOX = re.compile(r"(user unknown|unknown user|no such user|does not exist|doesn.t exist|mailbox (not found|unavailable|does not exist)|"
                        r"invalid (recipient|mailbox|address)|recipient (not found|rejected|address rejected)|address rejected|no mailbox|5\.1\.1|5\.1\.10)", re.I)
_probe_cache = {}


def _mx_hosts(domain):
    import dns.resolver
    try:
        ans = sorted(dns.resolver.resolve(domain, "MX", lifetime=6), key=lambda r: r.preference)
        return [str(r.exchange).rstrip(".") for r in ans][:2]
    except Exception:
        return [domain]


def _rcpt(srv, addr):
    code, msg = srv.rcpt(addr)
    return code, (msg.decode("utf-8", "ignore") if isinstance(msg, bytes) else str(msg))


def probe(addr, timeout=10):
    """Ask the recipient's own mail server whether the mailbox exists, without sending anything.
    -> 'valid' (real mailbox accepted, made-up one refused), 'invalid' (server says no such mailbox), or
    'risky' (catch-all domain, no answer, port 25 blocked, temporary error, or a refusal that is not about the mailbox)."""
    a = (addr or "").strip().lower()
    if a in _probe_cache:
        return _probe_cache[a]
    res = "risky"
    domain = a.rsplit("@", 1)[-1]
    sender = os.getenv("SMTP_USER") or "postmaster@localhost.invalid"
    try:
        for host in _mx_hosts(domain):
            try:
                srv = smtplib.SMTP(host, 25, timeout=timeout)
            except Exception:
                continue
            try:
                srv.ehlo_or_helo_if_needed()
                srv.mail(sender)
                code, msg = _rcpt(srv, a)
                if code in (250, 251):
                    fake, _ = _rcpt(srv, f"zz{secrets.token_hex(5)}@{domain}")
                    res = "risky" if fake in (250, 251) else "valid"      # accepts everything -> catch-all, cannot tell
                elif 500 <= code < 600 and NO_MAILBOX.search(msg):
                    res = "invalid"
                try:
                    srv.rset()
                except Exception:
                    pass
            finally:
                try:
                    srv.quit()
                except Exception:
                    pass
            break
    except Exception:
        res = "risky"
    _probe_cache[a] = res
    return res
