import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Country, GeoZoneType
from .constants import COORDINATE_DECIMALS, GEOMETRY_BANDS, LOD_VERSION
from .lod import band_tolerance, bands_for, min_zoom, severity


async def build_geometry_package(country: Country, db: AsyncDBSession) -> dict[str, Any]:
    """Every zone of the country drawn on the map, without descriptions and time-dependent fields."""
    tolerances = {band: band_tolerance(band) for band in GEOMETRY_BANDS}
    rows = await Queries.GeoZone.get_package_rows(country.id, COORDINATE_DECIMALS, tolerances, db)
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
    features = [_feature(row) for row in rows if row.type is not GeoZoneType.UNKNOWN]
    return sorted(features, key=lambda feature: feature["properties"]["id"])


def _feature(row: Any) -> dict[str, Any]:
    geometry = json.loads(row.geometry)
    lod = min_zoom(row.diagonal_m, row.center_lat, row.type)

    return {
        "type": "Feature",
        "geometry": geometry,
        "geometry_lod": _bands(row, lod, _points(geometry)),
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
            "lod": lod,
            "severity": severity(row.type),
            "bbox": [round(value, COORDINATE_DECIMALS) for value in (row.min_lon, row.min_lat, row.max_lon, row.max_lat)],
            "area_m2": round(row.area_m2),
        },
    }


def _bands(row: Any, lod: int, full_points: int) -> dict[str, Any]:
    """Simplified geometry of the bands the zone is drawn in; a band left out means the full geometry is drawn,
    because simplifying gained nothing or gave no polygon."""
    bands = {}
    for band in bands_for(lod):
        stored = getattr(row, f"band_{band}")
        geometry = json.loads(stored) if stored else None
        if geometry and geometry["coordinates"] and _points(geometry) < full_points:
            bands[str(band)] = geometry

    return bands


def _points(geometry: dict[str, Any]) -> int:
    """Vertices of a Polygon or MultiPolygon."""
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return sum(len(ring) for polygon in polygons for ring in polygon)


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
