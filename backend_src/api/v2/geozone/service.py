from typing import Optional

from backend_src.api.exceptions import APIExceptions
from backend_src.cache import AsyncRedisSession, get_activity_pointer, get_geometry_pointer
from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country, GeoZoneType
from backend_src.storage import GEOZONE_BUCKET, Storage, activity_key, geometry_diff_key, geometry_key
from backend_src.storage.constants import PRESIGNED_TTL_SECONDS
from .schema import ActivityLink, GeometryLink, GeozoneDetails, GeozoneStateResponse, LayerStatus


async def geozone_state(
    country: Country, geometry_state_id: Optional[str], activity_state_id: Optional[str],
    redis: AsyncRedisSession, storage: Storage, db: AsyncDBSession,
) -> GeozoneStateResponse:
    """Links to what the client lacks; the worker builds the packages, nothing is built here."""
    tag = country.country_tag
    geometry = await get_geometry_pointer(redis, tag)
    activity = await get_activity_pointer(redis, tag)
    if geometry is None or activity is None:
        # the database is asked only here, a published country never gets this far
        if country.id not in {known.id for known in await Queries.Country.get_with_geo_zones(db)}:
            raise APIExceptions.not_found(f"No geo-zones in {tag}")
        raise APIExceptions.service_unavailable(f"Geo-zones of {tag} are not published yet")

    current = geometry["current"]
    if geometry_state_id == current:
        geometry_link = GeometryLink(state_id=current, status=LayerStatus.UP_TO_DATE, url=None)
    elif geometry_state_id in geometry["history"]:
        url = await storage.presigned_get(GEOZONE_BUCKET, geometry_diff_key(tag, geometry_state_id, current))  # type: ignore[arg-type]
        geometry_link = GeometryLink(state_id=current, status=LayerStatus.DIFF, url=url)
    else:
        url = await storage.presigned_get(GEOZONE_BUCKET, geometry_key(tag, current))
        geometry_link = GeometryLink(state_id=current, status=LayerStatus.FULL, url=url)

    windows = activity["current"]
    if activity_state_id == windows:
        status, url = LayerStatus.UP_TO_DATE, None
    else:
        status, url = LayerStatus.FULL, await storage.presigned_get(GEOZONE_BUCKET, activity_key(tag, windows))
    activity_link = ActivityLink(
        state_id=windows, geometry_state_id=activity["geometry_state_id"], status=status, url=url,
    )

    return GeozoneStateResponse(country=tag, geometry=geometry_link, activity=activity_link, expires_in=PRESIGNED_TTL_SECONDS)


async def geozone_details(zone_id: int, db: AsyncDBSession) -> GeozoneDetails:
    row = await Queries.GeoZone.get_details(zone_id, db)
    # zones of unknown type are not on the map
    if row is None or row.type is GeoZoneType.UNKNOWN:
        raise APIExceptions.not_found("Geo-zone not found")

    return GeozoneDetails(
        id=row.id, tag=row.tag, description_pl=row.description_pl, description_en=row.description_en, contact=row.contact,
    )
