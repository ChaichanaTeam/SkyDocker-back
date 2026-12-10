from backend_src.models import GeoZoneType


# Raised when the lod formula or the package layout changes, the new value makes a new geometry version
LOD_VERSION = 2

# lod is the lowest integer map zoom at which a zone is drawn; from the highest one every zone is drawn
LOD_MIN_ZOOM = 6
LOD_MAX_ZOOM = 12

# A zone is drawn once its bbox diagonal is at least this long on screen
LOD_MIN_SIZE_PX = 12

# Web mercator metres per pixel at zoom 0 on the equator
METRES_PER_PX_Z0 = 156543.03

# Strict zones are drawn this many zoom levels earlier than their size allows
LOD_STRICT_BONUS = {GeoZoneType.DRA_P: 2, GeoZoneType.DRA_R: 1}

# Lower zooms of the bands with pre-simplified geometry: 6-7, 8-9, 10-11; the full geometry is drawn from 12
GEOMETRY_BANDS = (6, 8, 10)

# About 0.1 m, enough for the map and stable for the hash
COORDINATE_DECIMALS = 6

# Versions a client can update from with a diff, older ones download the full package
GEOMETRY_HISTORY = 5

# Activity is always sent in full; the previous object stays for clients that just got a link to it
ACTIVITY_HISTORY = 2
