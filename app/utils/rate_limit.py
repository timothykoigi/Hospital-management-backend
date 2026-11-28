"""A small in-memory rate limiter (per client IP, per scope).

Good enough for a learning project and a single server process. In production use a
shared store (e.g. Redis) or a reverse proxy, because this counter is lost on restart and
is not shared between worker processes.
"""
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import current_app, request

from app.utils.errors import TooManyRequests


class RateLimiter:
    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key, limit, window_seconds):
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and now - hits[0] > window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = int(window_seconds - (now - hits[0])) + 1
                return False, retry_after
            hits.append(now)
            return True, 0


def rate_limit(scope):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if current_app.config.get("RATELIMIT_ENABLED"):
                limit, window = current_app.config["RATE_LIMITS"][scope]
                limiter = current_app.extensions["rate_limiter"]
                allowed, retry_after = limiter.check(f"{scope}:{request.remote_addr}", limit, window)
                if not allowed:
                    raise TooManyRequests(headers={"Retry-After": str(retry_after)})
            return fn(*args, **kwargs)

        return wrapper

    return decorator
