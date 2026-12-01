"""
Rate limiting that protects people without punishing a whole campus.

Many students share one Wi-Fi address, so we never block an address for ordinary use. We block:
  * one EMAIL after 5 wrong passwords in 15 minutes (an attacker guessing one account)
  * one ADDRESS only after 100 wrong passwords in 15 minutes (a bot trying many accounts)
  * one USER who starts payments too often (a way to spam someone's phone with M-Pesa prompts)

Counters live in Django's cache and fix themselves when the time window ends.
Under the development server the cache is per process: restarting `runserver` clears every block.
In production, use a cache that all server processes share (Phase 14).
"""
import os
import sys
import time

from django.core.cache import cache
from rest_framework.exceptions import Throttled

# None = automatic: limits are off while `manage.py test` runs (so tests do not block each other)
# and on everywhere else. The throttling tests switch it on.
ENABLED = None


def is_enabled():
    if ENABLED is not None:
        return ENABLED
    return not (len(sys.argv) > 1 and sys.argv[1] == "test")


def client_ip(request):
    """
    The caller's address. Behind our own reverse proxy (production) set TRUST_X_FORWARDED_FOR=true
    and we use the LAST address in the header, the one our proxy added. Never trust the first one:
    the caller can write anything there. Without the setting, the connection's own address is used.
    """
    if os.getenv("TRUST_X_FORWARDED_FOR", "").strip().lower() == "true":
        parts = [p.strip() for p in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if p.strip()]
        if parts:
            return parts[-1]
    return request.META.get("REMOTE_ADDR") or "unknown"


def _key(name):
    return f"rl:{name}"


def hit(name, window):
    """Record one event in a fixed time window. Returns how many events there have been in it."""
    if not is_enabled():
        return 0
    key = _key(name)
    if cache.add(key, 0, timeout=window):  # the first event starts a new window
        cache.set(key + ":until", time.time() + window, timeout=window)
    try:
        return cache.incr(key)
    except ValueError:  # the window ended between the two lines above
        cache.set(key, 1, timeout=window)
        cache.set(key + ":until", time.time() + window, timeout=window)
        return 1


def count(name):
    return cache.get(_key(name), 0)


def blocked(name, limit):
    return is_enabled() and count(name) >= limit


def reset(name):
    cache.delete_many([_key(name), _key(name) + ":until"])


def retry_after(name):
    until = cache.get(_key(name) + ":until")
    return max(1, int(until - time.time())) if until else 1


def raise_throttled(name, message):
    wait = retry_after(name)
    minutes = max(1, -(-wait // 60))
    raise Throttled(wait=wait, detail=f"{message} Try again in {minutes} minute(s).")


def enforce(name, limit, window, message):
    """Count this request and refuse it once the limit is passed."""
    if hit(name, window) > limit:
        raise_throttled(name, message)
