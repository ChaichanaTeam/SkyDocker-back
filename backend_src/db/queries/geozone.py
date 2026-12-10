from datetime import datetime
from typing import Collection, Mapping, Optional

from sqlalchemy import Row, case, cast, exists, func, select
from sqlalchemy.orm import joinedload
from geoalchemy2 import Geography
from geoalchemy2.functions import ST_DWithin, ST_Intersects, ST_MakeEnvelope, ST_MakePoint, ST_SetSRID

from backend_src.db import AsyncDBSession
from backend_src.models import ActivityTime, GeoZone


async def get_all_by_bbox(x1: float, y1: float, x2: float, y2: float, country_id: int, db: AsyncDBSession) -> list[GeoZone]:
    result = await db.execute(
        select(GeoZone)
        .where(
            GeoZone.country_id == country_id,
            ST_Intersects(GeoZone.zone_polygon, ST_MakeEnvelope(x1, y1, x2, y2, 4326))
        )
        .options(joinedload(GeoZone.country))
    )

    return result.scalars().all() # type: ignore


async def get_all_at_point(lon: float, lat: float, below_ft: int, country_id: int, db: AsyncDBSession) -> list[GeoZone]:
    """Zones over the point whose lower limit is below ``below_ft`` above mean sea level."""
    result = await db.execute(
        select(GeoZone)
        .where(
            GeoZone.country_id == country_id,
            ST_Intersects(GeoZone.zone_polygon, ST_SetSRID(ST_MakePoint(lon, lat), 4326)),
            GeoZone.lower_limit_ft < below_ft,
        )
        .options(joinedload(GeoZone.country))
    )

    return list(result.scalars().all())


async def get_all_in_radius(lon: float, lat: float, radius_m: int, below_ft: int, country_id: int, db: AsyncDBSession) -> list[GeoZone]:
    """Zones within ``radius_m`` of the point whose lower limit is below ``below_ft`` above mean sea level."""
    geography = Geography(srid=4326)
    point = cast(ST_SetSRID(ST_MakePoint(lon, lat), 4326), geography)
    result = await db.execute(
        select(GeoZone)
        .where(
            GeoZone.country_id == country_id,
            ST_DWithin(cast(GeoZone.zone_polygon, geography), point, radius_m),
            GeoZone.lower_limit_ft < below_ft,
        )
        .options(joinedload(GeoZone.country))
    )

    return list(result.scalars().unique().all())


async def get_windows_ending_after(zone_ids: Collection[int], moment: datetime, db: AsyncDBSession) -> list[ActivityTime]:
    if not zone_ids:
        return []

    result = await db.execute(
        select(ActivityTime)
        .where(ActivityTime.geo_zone_id.in_(zone_ids), ActivityTime.ends_at > moment)
        .order_by(ActivityTime.start_at)
    )

    return list(result.scalars().all())


async def get_sync_states(country_id: int, db: AsyncDBSession) -> list[Row]:
    """Fields the sync compares, without geometry and descriptions."""
    result = await db.execute(
        select(
            GeoZone.id, GeoZone.external_id, GeoZone.parent_id, GeoZone.tag, GeoZone.type,
            GeoZone.source_type, GeoZone.activity_mode, GeoZone.source_modified_at,
        )
        .where(GeoZone.country_id == country_id)
    )

    return list(result.all())


async def get_activity_targets(country_id: int, db: AsyncDBSession) -> list[Row]:
    """Zones activity windows can be matched to by name."""
    result = await db.execute(
        select(GeoZone.id, GeoZone.tag, GeoZone.activity_mode, GeoZone.lower_limit_ft, GeoZone.upper_limit_ft)
        .where(GeoZone.country_id == country_id)
    )

    return list(result.all())


async def get_activity_windows(country_id: int, db: AsyncDBSession) -> list[Row]:
    result = await db.execute(
        select(
            ActivityTime.id, ActivityTime.geo_zone_id, ActivityTime.source, ActivityTime.source_ref,
            ActivityTime.start_at, ActivityTime.ends_at, ActivityTime.lower_limit_ft, ActivityTime.upper_limit_ft,
        )
        .join(GeoZone, GeoZone.id == ActivityTime.geo_zone_id)
        .where(GeoZone.country_id == country_id)
    )

    return list(result.all())


async def get_package_rows(
    country_id: int, coordinate_decimals: int, band_tolerances: Mapping[int, float], db: AsyncDBSession,
) -> list[Row]:
    """Visual fields of the zones with the GeoJSON geometry, its bbox, geodesic area in m², bbox diagonal in metres
    and bbox centre latitude; ``band_{zoom}`` holds the geometry simplified with the tolerance of that zoom."""
    polygon = GeoZone.zone_polygon
    geography = Geography(srid=4326)
    south_west = cast(ST_SetSRID(ST_MakePoint(func.ST_XMin(polygon), func.ST_YMin(polygon)), 4326), geography)
    north_east = cast(ST_SetSRID(ST_MakePoint(func.ST_XMax(polygon), func.ST_YMax(polygon)), 4326), geography)

    # some PANSA polygons intersect themselves; the fixed ones may become multipolygons
    valid = case((func.ST_IsValid(polygon), polygon), else_=func.ST_CollectionExtract(func.ST_MakeValid(polygon), 3))
    mercator = func.ST_Transform(valid, 3857)
    bands = [
        func.ST_AsGeoJSON(
            func.ST_Transform(func.ST_SimplifyPreserveTopology(mercator, tolerance), 4326), coordinate_decimals,
        ).label(f"band_{zoom}")
        for zoom, tolerance in band_tolerances.items()
    ]

    result = await db.execute(
        select(
            GeoZone.id, GeoZone.parent_id, GeoZone.type, GeoZone.tag, GeoZone.lower_limit_ft, GeoZone.upper_limit_ft,
            GeoZone.valid_from, GeoZone.valid_to, GeoZone.activity_mode,
            func.ST_AsGeoJSON(polygon, coordinate_decimals).label("geometry"),
            *bands,
            func.ST_XMin(polygon).label("min_lon"), func.ST_YMin(polygon).label("min_lat"),
            func.ST_XMax(polygon).label("max_lon"), func.ST_YMax(polygon).label("max_lat"),
            func.ST_Area(cast(polygon, geography)).label("area_m2"),
            func.ST_Distance(south_west, north_east).label("diagonal_m"),
            ((func.ST_YMin(polygon) + func.ST_YMax(polygon)) / 2).label("center_lat"),
        )
        .where(GeoZone.country_id == country_id)
        .order_by(GeoZone.id)
    )

    return list(result.all())


async def get_package_windows(country_id: int, db: AsyncDBSession) -> list[Row]:
    """Activity windows with the type of their zone; ended windows are already deleted by the activity sync."""
    result = await db.execute(
        select(
            ActivityTime.geo_zone_id, GeoZone.type.label("zone_type"), ActivityTime.start_at, ActivityTime.ends_at,
            ActivityTime.lower_limit_ft, ActivityTime.upper_limit_ft, ActivityTime.source,
        )
        .join(GeoZone, GeoZone.id == ActivityTime.geo_zone_id)
        .where(GeoZone.country_id == country_id)
    )

    return list(result.all())


async def get_details(zone_id: int, db: AsyncDBSession) -> Optional[Row]:
    """Texts of a zone that the map package leaves out."""
    result = await db.execute(
        select(GeoZone.id, GeoZone.type, GeoZone.tag, GeoZone.description_pl, GeoZone.description_en, GeoZone.contact)
        .where(GeoZone.id == zone_id)
    )

    return result.one_or_none()


async def any_stored(db: AsyncDBSession) -> bool:
    """Whether the catalog sync has stored any geo-zone yet."""
    result = await db.execute(select(exists().where(GeoZone.id.is_not(None))))

    return bool(result.scalar())
