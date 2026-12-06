import hashlib
from typing import Any, Iterable

from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country, GeoZoneType
from .geometry import canonical_bytes, utc_instant


async def build_activity_package(country: Country, geometry_state_id: str, db: AsyncDBSession) -> dict[str, Any]:
    """Activity windows of the zones of the geometry version ``geometry_state_id``.

    Permanent zones are always active and have no windows; inherited zones follow the windows of their parent.
    Up to ``covered_until`` a scheduled zone without windows is not reserved, later (or when it is null) its
    activity is unknown; it changes with every successful activity sync, and so does the version.
    """
    windows = build_windows(await Queries.GeoZone.get_package_windows(country.id, db))
    content = {
        "country": country.country_tag,
        "geometry_state_id": geometry_state_id,
        "synced_at": utc_instant(country.activity_synced_at),
        "covered_until": utc_instant(country.activity_covered_until),
        "windows": windows,
    }

    return {
        "type": "ActivityLayer",
        **content,
        "state_id": hashlib.sha256(canonical_bytes(content)).hexdigest(),
    }


def build_windows(rows: Iterable[Any]) -> list[dict[str, Any]]:
    """Windows in a stable order; a null limit means the zone's own limit.

    Zones of unknown type are not in the geometry, so their windows are skipped too.
    """
    windows = [
        {
            "zone_id": row.geo_zone_id,
            "start": utc_instant(row.start_at),
            "end": utc_instant(row.ends_at),
            "lower_limit_ft": row.lower_limit_ft,
            "upper_limit_ft": row.upper_limit_ft,
            "source": row.source.value,
        }
        for row in rows
        if row.zone_type is not GeoZoneType.UNKNOWN
    ]

    # windows of one zone with the same start differ in other fields, the bytes settle their order
    return sorted(windows, key=lambda window: (window["zone_id"], window["start"], canonical_bytes(window)))
