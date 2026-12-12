"""Small, cache-backed throttling helpers for customer authentication endpoints."""
import hashlib

from django.core.cache import cache


AUTH_ATTEMPT_WINDOW_SECONDS = 15 * 60
LOGIN_ATTEMPT_LIMIT = 5
SIGNUP_ATTEMPT_LIMIT = 10


def _attempt_key(request, scope):
    # Do not trust X-Forwarded-For here: clients can spoof it unless the proxy
    # chain is explicitly configured. REMOTE_ADDR is supplied by the WSGI server.
    remote_addr = request.META.get("REMOTE_ADDR", "unknown")
    digest = hashlib.sha256(remote_addr.encode("utf-8")).hexdigest()
    return f"customer-auth:{scope}:{digest}"


def is_rate_limited(request, scope, limit):
    return int(cache.get(_attempt_key(request, scope), 0)) >= limit


def record_failed_attempt(request, scope):
    key = _attempt_key(request, scope)
    if not cache.add(key, 1, timeout=AUTH_ATTEMPT_WINDOW_SECONDS):
        try:
            cache.incr(key)
        except ValueError:
            # The key may expire between get/add/incr; recreate the window.
            cache.add(key, 1, timeout=AUTH_ATTEMPT_WINDOW_SECONDS)


def clear_failed_attempts(request, scope):
    cache.delete(_attempt_key(request, scope))
