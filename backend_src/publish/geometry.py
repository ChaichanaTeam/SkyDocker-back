import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country, GeoZoneType
from .constants import COORDINATE_DECIMALS, LOD_VERSION
from .lod import min_zoom, severity


async def build_geometry_package(country: Country, db: AsyncDBSession) -> dict[str, Any]:
    """Every zone of the country drawn on the map, without descriptions and time-dependent fields."""
    rows = await Queries.GeoZone.get_package_rows(country.id, COORDINATE_DECIMALS, db)
    features = build_features(rows)

    return {
        "type": "FeatureCollection",
        "country": country.country_tag,
        "lod_version": LOD_VERSION,
        "state_id": state_id(country.country_tag, features),
        "features": features,
    }


def build_features(rows: Iterable[Any]) -> list[dict[str, Any]]:
    """GeoJSON features sorted by zone id; zones of unknown type stay on the backend."""
    features = [
        {
            "type": "Feature",
            "geometry": json.loads(row.geometry),
            "properties": {
                "id": row.id,
                "parent_id": row.parent_id,
                "type": row.type.value,
                "tag": row.tag,
                "lower_limit_ft": row.lower_limit_ft,
                "upper_limit_ft": row.upper_limit_ft,
                "valid_from": utc_instant(row.valid_from),
                "valid_to": utc_instant(row.valid_to),
                "activity_mode": row.activity_mode.value,
                "lod": min_zoom(row.diagonal_m, row.center_lat, row.type),
                "severity": severity(row.type),
            },
        }
        for row in rows
        if row.type is not GeoZoneType.UNKNOWN
    ]

    return sorted(features, key=lambda feature: feature["properties"]["id"])


def canonical_bytes(value: Any) -> bytes:
    """The same content always gives the same bytes, so hashes of equal packages match."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def state_id(country_tag: str, features: list[dict[str, Any]]) -> str:
    content = {"country": country_tag, "lod_version": LOD_VERSION, "features": features}
    return hashlib.sha256(canonical_bytes(content)).hexdigest()


def utc_instant(moment: Optional[datetime]) -> Optional[str]:
    """UTC ISO-8601 with Z; the database stores time zone aware values."""
    if moment is None:
        return None
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
