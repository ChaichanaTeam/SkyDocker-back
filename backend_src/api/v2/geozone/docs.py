from backend_src.api.shared_schemas import GeoJson


GEOZONE_BASELINE = {
    "name": "Get GeoZone map",
    "summary": "Get GeoZone map",
    "description": "Fetches all geo-zones that are currently active in requested country.\n\n"
                    "Fetch is valid 24h, after must be updated\n\n"
                    "Every geo-zone is separated with LOD level\n\n"
                    "The response is a GeoJSON collection of geo-zones. Each zone carries:\n\n"
                    "- `active_now`: whether the zone restricts flights right now. Permanent zones are active "
                    "within their validity dates, scheduled ones only in an activity window, "
                    "inherited ones (e.g. ATZ 1 km and 6 km rings) in a window of their parent zone.\n"
                    "- `activity_time`: current and upcoming windows from AUP/UUP and NOTAMs, "
                    "empty for permanent zones.\n"
                    "- `height_rule`: heights above ground for the open category while the zone is active. "
                    "Up to `free_m` a check-in is enough, up to `max_m` the zone manager consent "
                    "or a mission plan is needed.\n\n"
                    "Zone and window limits are in feet above mean sea level, `height_rule` is in metres above ground.\n\n"
                    "With `height_m` only what a drone flying that high can reach is returned. There is no flight point "
                    "on a map, so the highest ground inside each zone (from the terrain sync) plus `height_m` and 50 m "
                    "of margin is taken: zones starting at or above it are left out, and so are activity windows "
                    "reserved only above it, so `active_now` turns false when such windows are all the zone has. "
                    "Zones without a measured ground height are always kept. For a precise answer at one place "
                    "use the point request.",
    "response_model": GeoJson,
    "responses": {
        200: { "description": "GeoJSON collection of geo-zones in the bounding box" },
        404: { "description": "No geo-zone found in the bounding box" }
    }
}
