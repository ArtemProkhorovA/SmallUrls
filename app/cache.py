import json
import redis.asyncio as aioredis
from typing import Any, Optional

from app.config import settings


class CacheManager:
    def __init__(self):
        self._client: Optional[aioredis.Redis] = None

    async def get_client(self) -> aioredis.Redis:
        if self._client is None:
            self._client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._client

    async def get(self, key: str) -> Optional[Any]:
        client = await self.get_client()
        value = await client.get(key)
        if value is None:
            return None
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value

    async def set(self, key: str, value: Any, ttl: int = 3600) -> None:
        client = await self.get_client()
        serialized = json.dumps(value, default=str)
        await client.setex(key, ttl, serialized)

    async def delete(self, key: str) -> None:
        client = await self.get_client()
        await client.delete(key)

    async def delete_pattern(self, pattern: str) -> None:
        client = await self.get_client()
        keys = await client.keys(pattern)
        if keys:
            await client.delete(*keys)

    async def increment(self, key: str) -> int:
        client = await self.get_client()
        return await client.incr(key)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None


def cache_key_redirect(short_code: str) -> str:
    return f"redirect:{short_code}"


def cache_key_stats(short_code: str) -> str:
    return f"stats:{short_code}"


def cache_key_search(original_url: str) -> str:
    return f"search:{original_url}"


def cache_key_link(short_code: str) -> str:
    return f"link:{short_code}"


cache_manager = CacheManager()
