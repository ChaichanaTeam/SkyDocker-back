import gzip
import json
from contextlib import AsyncExitStack
from typing import Any, NamedTuple, Optional

import aiohttp
from botocore.exceptions import BotoCoreError, ClientError
from loguru import logger

from backend_src.cache import AsyncRedisSession, save_activity_pointer, save_geometry_pointer
from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country
from backend_src.storage import (
    GEOZONE_BUCKET, Storage, activity_key, activity_manifest_key, activity_prefix,
    geometry_diff_key, geometry_key, geometry_manifest_key, geometry_prefix, open_storage,
)
from backend_src.sync import UpstreamUnavailable
from .activity import build_activity_package
from .constants import ACTIVITY_HISTORY, GEOMETRY_HISTORY
from .diff import build_diff
from .geometry import build_geometry_package, canonical_bytes
from .reports import PublishReport


_GEOMETRY_TYPE = "application/geo+json"
_ACTIVITY_TYPE = "application/json"
_SHORT_ID = 12


class _Outcome(NamedTuple):
    state_id: str
    published: bool
    diffs: int
    deleted: int


async def publish_layers(db: AsyncDBSession, redis: AsyncRedisSession, storage: Optional[Storage] = None) -> PublishReport:
    """Publishes the changed layers of every country: geometry with diffs from recent versions, then activity
    built for the current geometry."""
    countries = await Queries.Country.get_with_geo_zones(db)
    geometry: list[_Outcome] = []
    activity: list[_Outcome] = []

    async with AsyncExitStack() as stack:
        if storage is None:
            storage = await stack.enter_async_context(open_storage())
        try:
            for country in countries:
                geometry.append(await _publish_geometry(country, db, redis, storage))
                activity.append(await _publish_activity(country, geometry[-1].state_id, db, redis, storage))
        except (BotoCoreError, ClientError, aiohttp.ClientError) as exc:
            raise UpstreamUnavailable(f"Storage request failed: {exc}")

    return PublishReport(
        geometry_published=sum(outcome.published for outcome in geometry),
        geometry_unchanged=sum(not outcome.published for outcome in geometry),
        diffs=sum(outcome.diffs for outcome in geometry),
        activity_published=sum(outcome.published for outcome in activity),
        activity_unchanged=sum(not outcome.published for outcome in activity),
        deleted=sum(outcome.deleted for outcome in [*geometry, *activity]),
        state_ids=[
            f"{country.country_tag}:{shapes.state_id[:_SHORT_ID]}/{windows.state_id[:_SHORT_ID]}"
            for country, shapes, windows in zip(countries, geometry, activity)
        ],
    )


async def _publish_geometry(country: Country, db: AsyncDBSession, redis: AsyncRedisSession, storage: Storage) -> _Outcome:
    tag = country.country_tag
    package = await build_geometry_package(country, db)
    new_id = package["state_id"]
    manifest = await _read_json(storage, geometry_manifest_key(tag))

    if manifest is not None and manifest["current"] == new_id:
        # the pointer may be missing, e.g. after Redis lost its data
        await save_geometry_pointer(redis, tag, manifest)
        return _Outcome(new_id, published=False, diffs=0, deleted=0)

    await _put_package(storage, geometry_key(tag, new_id), package, _GEOMETRY_TYPE)

    # a version can come back, e.g. after a reverted PANSA change; it is kept once, as the newest
    earlier = [state_id for state_id in (manifest["history"] if manifest else []) if state_id != new_id]
    history = [*earlier, new_id][-GEOMETRY_HISTORY:]

    diffs = 0
    for old_id in history[:-1]:
        old = await _read_json(storage, geometry_key(tag, old_id))
        if old is None:
            logger.warning(f"Geometry {tag}:{old_id[:_SHORT_ID]} is missing from the storage, no diff from it")
            continue
        await _put_package(storage, geometry_diff_key(tag, old_id, new_id), build_diff(old, package), _GEOMETRY_TYPE)
        diffs += 1

    manifest = {"current": new_id, "history": history}
    # written last, so a failed run leaves the previous version current
    await _put_manifest(storage, geometry_manifest_key(tag), manifest)
    await save_geometry_pointer(redis, tag, manifest)

    keep = {geometry_manifest_key(tag)}
    keep |= {geometry_key(tag, state_id) for state_id in history}
    keep |= {geometry_diff_key(tag, state_id, new_id) for state_id in history[:-1]}
    deleted = await _delete_except(storage, geometry_prefix(tag), keep)

    logger.info(f"Geometry {tag}:{new_id[:_SHORT_ID]} published with {diffs} diffs, {deleted} outdated objects deleted")
    return _Outcome(new_id, published=True, diffs=diffs, deleted=deleted)


async def _publish_activity(
    country: Country, geometry_state_id: str, db: AsyncDBSession, redis: AsyncRedisSession, storage: Storage,
) -> _Outcome:
    tag = country.country_tag
    package = await build_activity_package(country, geometry_state_id, db)
    new_id = package["state_id"]
    manifest = await _read_json(storage, activity_manifest_key(tag))

    if manifest is not None and manifest["current"] == new_id:
        await save_activity_pointer(redis, tag, manifest)
        return _Outcome(new_id, published=False, diffs=0, deleted=0)

    await _put_package(storage, activity_key(tag, new_id), package, _ACTIVITY_TYPE)

    earlier = [state_id for state_id in (manifest["history"] if manifest else []) if state_id != new_id]
    history = [*earlier, new_id][-ACTIVITY_HISTORY:]
    manifest = {"current": new_id, "geometry_state_id": geometry_state_id, "history": history}
    await _put_manifest(storage, activity_manifest_key(tag), manifest)
    await save_activity_pointer(redis, tag, manifest)

    keep = {activity_manifest_key(tag)} | {activity_key(tag, state_id) for state_id in history}
    deleted = await _delete_except(storage, activity_prefix(tag), keep)

    logger.info(f"Activity {tag}:{new_id[:_SHORT_ID]} published with {len(package['windows'])} windows")
    return _Outcome(new_id, published=True, diffs=0, deleted=deleted)


async def _delete_except(storage: Storage, prefix: str, keep: set[str]) -> int:
    outdated = [stored.key for stored in await storage.list_objects(GEOZONE_BUCKET, prefix) if stored.key not in keep]
    await storage.delete_objects(GEOZONE_BUCKET, outdated)
    return len(outdated)


async def _put_package(storage: Storage, key: str, content: dict[str, Any], content_type: str) -> None:
    # mtime=0 keeps the bytes of equal content equal
    body = gzip.compress(canonical_bytes(content), mtime=0)
    await storage.put_object(GEOZONE_BUCKET, key, body, content_type, content_encoding="gzip")


async def _put_manifest(storage: Storage, key: str, manifest: dict[str, Any]) -> None:
    await storage.put_object(GEOZONE_BUCKET, key, json.dumps(manifest).encode(), "application/json")


async def _read_json(storage: Storage, key: str) -> Optional[dict[str, Any]]:
    """A package or a manifest, None when it is not stored."""
    try:
        body = await storage.get_object(GEOZONE_BUCKET, key)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
            return None
        raise

    # packages are gzip-encoded, some clients decompress them on their own
    return json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
