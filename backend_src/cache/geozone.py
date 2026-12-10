import json
from typing import Any, Optional

from .client import AsyncRedisSession
from .keys import activity_pointer_key, geometry_pointer_key


async def save_geometry_pointer(redis: AsyncRedisSession, country_tag: str, manifest: dict[str, Any]) -> None:
    """Current geometry version of the country and the versions a diff to it exists from."""
    await redis.set(geometry_pointer_key(country_tag), json.dumps(manifest))


async def get_geometry_pointer(redis: AsyncRedisSession, country_tag: str) -> Optional[dict[str, Any]]:
    stored = await redis.get(geometry_pointer_key(country_tag))
    return json.loads(stored) if stored else None


async def save_activity_pointer(redis: AsyncRedisSession, country_tag: str, manifest: dict[str, Any]) -> None:
    """Current activity version of the country and the geometry version it was built for."""
    await redis.set(activity_pointer_key(country_tag), json.dumps(manifest))


async def get_activity_pointer(redis: AsyncRedisSession, country_tag: str) -> Optional[dict[str, Any]]:
    stored = await redis.get(activity_pointer_key(country_tag))
    return json.loads(stored) if stored else None
