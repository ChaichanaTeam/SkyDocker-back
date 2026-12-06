import math

from backend_src.models import GeoZoneType
from .constants import GEOMETRY_BANDS, LOD_MAX_ZOOM, LOD_MIN_SIZE_PX, LOD_MIN_ZOOM, LOD_STRICT_BONUS, METRES_PER_PX_Z0


# GeoZoneType lists the types from the strictest to the mildest, unknown is not sent to clients
_RANKED = [member for member in GeoZoneType if member is not GeoZoneType.UNKNOWN]


def severity(zone_type: GeoZoneType) -> int:
    """Higher is stricter and drawn on top: dra_p 8 ... dra_i 1."""
    return len(_RANKED) - _RANKED.index(zone_type)


def min_zoom(diagonal_m: float, lat: float, zone_type: GeoZoneType) -> int:
    """Lowest integer map zoom at which the zone's bbox diagonal takes LOD_MIN_SIZE_PX on screen."""
    if diagonal_m <= 0:
        return LOD_MAX_ZOOM

    zoom = math.ceil(math.log2(METRES_PER_PX_Z0 * math.cos(math.radians(lat)) * LOD_MIN_SIZE_PX / diagonal_m))
    zoom -= LOD_STRICT_BONUS.get(zone_type, 0)

    return max(LOD_MIN_ZOOM, min(LOD_MAX_ZOOM, zoom))


def band_tolerance(zoom: int) -> float:
    """One pixel at the zoom in Web Mercator metres, the simplification tolerance of the band starting there."""
    return METRES_PER_PX_Z0 / 2 ** zoom


def bands_for(lod: int) -> list[int]:
    """Bands a zone is drawn in: those whose zooms reach its lod, e.g. lod 7 -> 6, 8, 10 and lod 12 -> none."""
    return [band for band in GEOMETRY_BANDS if band + 1 >= lod]
