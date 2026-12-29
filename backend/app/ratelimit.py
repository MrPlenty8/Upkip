import logging
import threading
import time

import redis

from app.config import get_settings
from app.errors import RateLimited

log = logging.getLogger("upkeep")
_local: dict[str, tuple[int, float]] = {}
_lock = threading.Lock()
_client: redis.Redis | None = None


def _redis() -> redis.Redis | None:
    global _client
    url = get_settings().redis_url
    if url and _client is None:
        _client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
    return _client if url else None


def _count_local(key: str, window: int) -> int:
    with _lock:
        t = time.monotonic()
        if len(_local) > 10_000:
            for k in [k for k, (_, end) in _local.items() if end < t]:
                del _local[k]
        count, end = _local.get(key, (0, t + window))
        if end < t:
            count, end = 0, t + window
        _local[key] = (count + 1, end)
        return count + 1


def hit(scope: str, identity: str, limit: int, window: int) -> None:
    """Count one attempt; raise RateLimited above `limit` per `window` seconds."""
    key = f"rl:{scope}:{identity}"
    client = _redis()
    count = None
    if client is not None:
        try:
            pipe = client.pipeline()
            pipe.set(key, 0, ex=window, nx=True)
            pipe.incr(key)
            count = pipe.execute()[1]
        except redis.RedisError:
            log.warning("redis unavailable; rate limiting per process")
    if count is None:
        count = _count_local(key, window)
    if count > limit:
        raise RateLimited


def reset() -> None:
    """Clear every counter. Used by tests."""
    _local.clear()
    if client := _redis():
        for key in client.scan_iter("rl:*"):
            client.delete(key)
