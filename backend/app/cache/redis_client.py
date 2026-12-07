import json
import logging
from typing import Any, Optional
import redis.asyncio as aioredis
from app.config import get_settings

log = logging.getLogger("omnimind.cache")
_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _client
    if _client is None:
        _client = aioredis.from_url(get_settings().redis_url, decode_responses=True,
                                    socket_timeout=3, socket_connect_timeout=3)
    return _client


async def cache_get(key: str) -> Optional[Any]:
    try:
        v = await get_redis().get(key)
        return json.loads(v) if v else None
    except Exception as e:  # cache failure must never break a request
        log.warning("redis get failed: %s", type(e).__name__)
        return None


async def cache_set(key: str, value: Any, ttl: int = 300) -> None:
    try:
        await get_redis().set(key, json.dumps(value), ex=ttl)
    except Exception as e:
        log.warning("redis set failed: %s", type(e).__name__)


async def cache_delete_prefix(prefix: str) -> None:
    try:
        async for k in get_redis().scan_iter(match=prefix + "*"):
            await get_redis().delete(k)
    except Exception as e:
        log.warning("redis delete failed: %s", type(e).__name__)


async def rate_limit(identity: str, limit: int, window_s: int = 60) -> tuple[bool, int]:
    """Fixed-window limiter. Returns (allowed, remaining). Fails open if Redis is down."""
    try:
        r = get_redis()
        key = f"rl:{identity}"
        n = await r.incr(key)
        if n == 1:
            await r.expire(key, window_s)
        return n <= limit, max(0, limit - n)
    except Exception as e:
        log.warning("rate limiter unavailable (failing open): %s", type(e).__name__)
        return True, limit


async def ping() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:
        return False
