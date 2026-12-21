"""Small sliding-window rate limiter (US-0.6: rate limiting on login).

Per process, in memory: enough for one api replica. Uses Redis when REDIS_URL is set so several
replicas share the count.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from .config import get_settings

_lock = threading.Lock()
_hits: dict[str, deque] = defaultdict(deque)


def _redis():
    url = get_settings().redis_url
    if not url:
        return None
    try:
        import redis

        return redis.Redis.from_url(url, socket_timeout=2)
    except Exception:
        return None


def allow(key: str, limit: int, window: int = 60) -> bool:
    """True if this call is within `limit` calls per `window` seconds for `key`."""
    if limit <= 0:
        return True
    r = _redis()
    if r is not None:
        try:
            bucket = f"rl:{key}:{int(time.time() // window)}"
            n = r.incr(bucket)
            if n == 1:
                r.expire(bucket, window + 5)
            return n <= limit
        except Exception:
            pass  # fall back to memory
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def reset() -> None:
    with _lock:
        _hits.clear()
