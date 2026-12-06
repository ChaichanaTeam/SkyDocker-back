import gzip
import json
from contextlib import AsyncExitStack
from typing import Any, NamedTuple, Optional

import aiohttp
from botocore.exceptions import BotoCoreError, ClientError
from loguru import logger

from backend_src.cache import AsyncRedisSession, save_geometry_pointer
from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country
from backend_src.storage import (
    GEOZONE_BUCKET, Storage, geometry_diff_key, geometry_key, geometry_manifest_key,
    geometry_prefix, open_storage,
)
from backend_src.sync import UpstreamUnavailable
from .constants import GEOMETRY_HISTORY
from .diff import build_diff
from .geometry import build_geometry_package, canonical_bytes
from .reports import GeometryPublishReport


_PACKAGE_TYPE = "application/geo+json"
_SHORT_ID = 12


class _Outcome(NamedTuple):
    state_id: str
    published: bool
    diffs: int
    deleted: int


async def publish_geometry(
    db: AsyncDBSession, redis: AsyncRedisSession, storage: Optional[Storage] = None,
) -> GeometryPublishReport:
    """Publishes a new geometry version of every country whose zones changed, with diffs from the recent versions."""
    countries = await Queries.Country.get_with_geo_zones(db)

    async with AsyncExitStack() as stack:
        if storage is None:
            storage = await stack.enter_async_context(open_storage())
        try:
            outcomes = [await _publish_country(country, db, redis, storage) for country in countries]
        except (BotoCoreError, ClientError, aiohttp.ClientError) as exc:
            raise UpstreamUnavailable(f"Storage request failed: {exc}")

    return GeometryPublishReport(
        published=sum(outcome.published for outcome in outcomes),
        unchanged=sum(not outcome.published for outcome in outcomes),
        diffs=sum(outcome.diffs for outcome in outcomes),
        deleted=sum(outcome.deleted for outcome in outcomes),
        state_ids=[f"{country.country_tag}:{outcome.state_id[:_SHORT_ID]}" for country, outcome in zip(countries, outcomes)],
    )


async def _publish_country(country: Country, db: AsyncDBSession, redis: AsyncRedisSession, storage: Storage) -> _Outcome:
    tag = country.country_tag
    package = await build_geometry_package(country, db)
    new_id = package["state_id"]
    manifest = await _read_manifest(storage, tag)

    if manifest is not None and manifest["current"] == new_id:
        # the pointer may be missing, e.g. after Redis lost its data
        await save_geometry_pointer(redis, tag, manifest)
        return _Outcome(new_id, published=False, diffs=0, deleted=0)

    await _put_package(storage, geometry_key(tag, new_id), package)

    # a version can come back, e.g. after a reverted PANSA change; it is kept once, as the newest
    earlier = [state_id for state_id in (manifest["history"] if manifest else []) if state_id != new_id]
    history = [*earlier, new_id][-GEOMETRY_HISTORY:]

    diffs = 0
    for old_id in history[:-1]:
        old = await _read_package(storage, geometry_key(tag, old_id))
        if old is None:
            logger.warning(f"Geometry {tag}:{old_id[:_SHORT_ID]} is missing from the storage, no diff from it")
            continue
        await _put_package(storage, geometry_diff_key(tag, old_id, new_id), build_diff(old, package))
        diffs += 1

    manifest = {"current": new_id, "history": history}
    # written last, so a failed run leaves the previous version current
    await storage.put_object(GEOZONE_BUCKET, geometry_manifest_key(tag), json.dumps(manifest).encode(), "application/json")
    await save_geometry_pointer(redis, tag, manifest)

    deleted = await _delete_outdated(storage, tag, manifest)
    logger.info(f"Geometry {tag}:{new_id[:_SHORT_ID]} published with {diffs} diffs, {deleted} outdated objects deleted")
    return _Outcome(new_id, published=True, diffs=diffs, deleted=deleted)


async def _delete_outdated(storage: Storage, country_tag: str, manifest: dict[str, Any]) -> int:
    """Packages that left the history and every diff except those from the history to the current version."""
    current = manifest["current"]
    keep = {geometry_manifest_key(country_tag)}
    keep |= {geometry_key(country_tag, state_id) for state_id in manifest["history"]}
    keep |= {geometry_diff_key(country_tag, state_id, current) for state_id in manifest["history"] if state_id != current}

    outdated = [
        stored.key for stored in await storage.list_objects(GEOZONE_BUCKET, geometry_prefix(country_tag))
        if stored.key not in keep
    ]
    await storage.delete_objects(GEOZONE_BUCKET, outdated)
    return len(outdated)


async def _put_package(storage: Storage, key: str, content: dict[str, Any]) -> None:
    # mtime=0 keeps the bytes of equal content equal
    body = gzip.compress(canonical_bytes(content), mtime=0)
    await storage.put_object(GEOZONE_BUCKET, key, body, _PACKAGE_TYPE, content_encoding="gzip")


async def _read_package(storage: Storage, key: str) -> Optional[dict[str, Any]]:
    body = await _get_or_none(storage, key)
    if body is None:
        return None
    # some clients decompress a gzip-encoded object on their own
    return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)


async def _read_manifest(storage: Storage, country_tag: str) -> Optional[dict[str, Any]]:
    body = await _get_or_none(storage, geometry_manifest_key(country_tag))
    return json.loads(body) if body is not None else None


async def _get_or_none(storage: Storage, key: str) -> Optional[bytes]:
    try:
        return await storage.get_object(GEOZONE_BUCKET, key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            return None
        raise
