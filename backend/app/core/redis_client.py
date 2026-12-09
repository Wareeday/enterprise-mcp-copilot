"""
Upstash Redis client wrapper for distributed sliding-window rate limiting
with transparent in-memory fallback when REDIS_URL is not configured.
"""

from collections import defaultdict, deque
import time
from typing import Deque, Dict, Optional, Tuple

from app.core.config import get_settings

try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None


class RateLimiter:
    def __init__(self) -> None:
        self._redis: Optional["aioredis.Redis"] = None
        self._memory_windows: Dict[str, Deque[float]] = defaultdict(deque)
        self._initialized = False

    async def init(self) -> None:
        if self._initialized:
            return
        settings = get_settings()
        if settings.REDIS_URL and aioredis is not None:
            try:
                client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
                await client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        self._initialized = True

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    async def check_rate_limit(self, key: str) -> Tuple[bool, int]:
        await self.init()
        settings = get_settings()
        limit = settings.RATE_LIMIT_REQUESTS
        window = settings.RATE_LIMIT_WINDOW_SECONDS
        now = time.time()

        if self._redis is not None:
            redis_key = f"rl:{key}"
            pipe = self._redis.pipeline()
            pipe.zremrangebyscore(redis_key, 0, now - window)
            pipe.zadd(redis_key, {str(now): now})
            pipe.zcard(redis_key)
            pipe.expire(redis_key, window)
            _, _, count, _ = await pipe.execute()
            remaining = max(0, limit - int(count))
            return int(count) <= limit, remaining

        dq = self._memory_windows[key]
        while dq and dq[0] < now - window:
            dq.popleft()
        dq.append(now)
        remaining = max(0, limit - len(dq))
        return len(dq) <= limit, remaining

    @property
    def backend_name(self) -> str:
        return "upstash-redis" if self._redis is not None else "in-memory-fallback"


rate_limiter = RateLimiter()
