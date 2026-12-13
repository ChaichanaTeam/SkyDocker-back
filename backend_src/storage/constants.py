VERIFICATION_BUCKET = "verification"
ORGANIZER_BUCKET = "organizer"
# Geo-zone packages for the map, public data, not encrypted
GEOZONE_BUCKET = "geozone"
# Drone model photos, public read, served by URL without signing
CATALOG_BUCKET = "catalog"
# Shown for every model without its own photo, uploaded by storage-init from data/photo/
GENERIC_PHOTO_KEY = "defaults/generic.webp"

PRESIGNED_TTL_SECONDS = 5 * 60
MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
MAX_PHOTO_SIZE = 5 * 1024 * 1024
# A photo key is never reused, so its object never changes
PHOTO_CACHE_CONTROL = "public, max-age=31536000, immutable"
MAX_DOCUMENTS = 6
MULTIPART_OVERHEAD = 1024 * 1024
