import json
from typing import Any, Optional

from .client import AsyncRedisSession
from .keys import geometry_pointer_key


async def save_geometry_pointer(redis: AsyncRedisSession, country_tag: str, manifest: dict[str, Any]) -> None:
    """Current geometry version of the country and the versions a diff to it exists from."""
    await redis.set(geometry_pointer_key(country_tag), json.dumps(manifest))


async def get_geometry_pointer(redis: AsyncRedisSession, country_tag: str) -> Optional[dict[str, Any]]:
    stored = await redis.get(geometry_pointer_key(country_tag))
    return json.loads(stored) if stored else None
