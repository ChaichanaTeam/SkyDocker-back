VERIFICATION_BUCKET = "verification"
ORGANIZER_BUCKET = "organizer"
# Geo-zone packages for the map, public data, not encrypted
GEOZONE_BUCKET = "geozone"
# Drone model photos, public read, served by URL without signing
CATALOG_BUCKET = "catalog"

PRESIGNED_TTL_SECONDS = 5 * 60
MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
MAX_DOCUMENTS = 6
MULTIPART_OVERHEAD = 1024 * 1024
