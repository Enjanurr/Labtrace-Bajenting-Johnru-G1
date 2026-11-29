import hashlib
import math
import time

from django.conf import settings
from django.core.cache import cache


def client_ip(request) -> str:
    """Return the client's IP address, respecting X-Forwarded-For when proxied."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or "unknown"


def make_key(scope: str, request, identifier: str = "") -> str:
    """Build a collision-free cache key scoped by action, client IP, and optional identifier."""
    ip = client_ip(request)
    raw = f"{ip}|{identifier.strip().lower()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    return f"rl:{scope}:{digest}"


def _defaults():
    max_attempts = getattr(settings, "AUTH_RATE_LIMIT_MAX_ATTEMPTS", 5)
    window = getattr(settings, "AUTH_RATE_LIMIT_WINDOW_SECONDS", 300)
    return max_attempts, window


def is_rate_limited(
    scope: str,
    request,
    identifier: str = "",
    max_attempts: int | None = None,
    window: int | None = None,
) -> tuple[bool, int]:
    """Return (limited, retry_after_seconds) without incrementing the counter."""
    default_max, _ = _defaults()
    limit = default_max if max_attempts is None else max_attempts
    entry = cache.get(make_key(scope, request, identifier))
    if not entry:
        return False, 0

    now = time.time()
    expires_at = entry.get("expires_at", 0)
    if entry.get("count", 0) >= limit and now < expires_at:
        return True, max(1, math.ceil(expires_at - now))
    return False, 0


def record_attempt(
    scope: str,
    request,
    identifier: str = "",
    window: int | None = None,
) -> int:
    """Increment the attempt count within the active window and return the new count."""
    _, default_window = _defaults()
    win = default_window if window is None else window
    key = make_key(scope, request, identifier)
    now = time.time()
    entry = cache.get(key)

    if entry and now < entry.get("expires_at", 0):
        count = entry["count"] + 1
        expires_at = entry["expires_at"]
    else:
        count = 1
        expires_at = now + win

    ttl = max(1, int(math.ceil(expires_at - now)))
    cache.set(key, {"count": count, "expires_at": expires_at}, timeout=ttl)
    return count


def clear_attempts(scope: str, request, identifier: str = "") -> None:
    """Reset the rate-limit counter for a scope/identifier pair."""
    cache.delete(make_key(scope, request, identifier))


def format_lockout_message(retry_after_seconds: int) -> str:
    """Format a user-friendly cooldown message rounded up to whole minutes."""
    mins = max(1, math.ceil(retry_after_seconds / 60))
    return f"Too many attempts. Please try again in {mins} minute{'s' if mins != 1 else ''}."
