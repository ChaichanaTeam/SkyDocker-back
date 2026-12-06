from .schema import GeozoneDetails, GeozoneStateResponse


GEOZONE_BASELINE = {
    "name": "Get GeoZone map",
    "summary": "Get GeoZone map",
    "description": "Links to the geo-zones of the country in two layers. The worker publishes a new version of a layer "
                    "only when its content changes; this request builds nothing and needs no token.\n\n"
                    "**Flow.** The first call is made without ids and returns `full` links for both layers. Store the "
                    "packages with their `state_id` values, then send them as `geometry_state_id` and "
                    "`activity_state_id`. A layer with status `up_to_date` has no link, `diff` links to the changes "
                    "since the version you sent, `full` links to the whole layer. Links are valid for `expires_in` "
                    "seconds and are served with `Content-Encoding: gzip`.\n\n"
                    "**Geometry layer** — a GeoJSON `FeatureCollection` with `country`, `lod_version` and `state_id`. "
                    "Feature properties:\n"
                    "- `id`: stable zone id; diffs and activity windows refer to it.\n"
                    "- `parent_id`, `type`, `tag`, `activity_mode`.\n"
                    "- `lower_limit_ft`, `upper_limit_ft`: feet above mean sea level.\n"
                    "- `valid_from`, `valid_to`: UTC instants, null when open.\n"
                    "- `lod`: the lowest integer map zoom at which the zone is drawn; draw it when "
                    "`lod <= floor(zoom)`.\n"
                    "- `severity`: higher is stricter and is drawn on top: dra_p 8, dra_r 7, dra_rh 6, dra_rm 5, "
                    "dra_rl 4, dra_t 3, dra_u 2, dra_i 1.\n"
                    "- `bbox`: `[min_lon, min_lat, max_lon, max_lat]`; `area_m2`: geodesic area in square metres.\n\n"
                    "Next to the full `geometry` each feature has `geometry_lod` with geometry simplified for the zoom "
                    "bands `\"6\"` (zooms 6–7), `\"8\"` (8–9) and `\"10\"` (10–11), with 1 px of the band's lowest zoom "
                    "as the tolerance; from zoom 12 the full geometry is drawn. Draw the band that contains "
                    "`floor(zoom)`; **a missing band means: draw `geometry`** (simplifying gained nothing there). "
                    "A band may be a `MultiPolygon`. Bands are for drawing only: at zoom 6 a band may differ from the "
                    "zone by about 1.5 km, so any check of a position against a zone uses `geometry`.\n\n"
                    "Descriptions and contacts are not in the package, load them on tap with `GET /geo-zone/{zone_id}`.\n\n"
                    "A **geometry diff** has `from`, `to` and `add` (features), `update` (features that replace the "
                    "ones with the same id) and `remove` (ids).\n\n"
                    "**Activity layer** — `windows` with `zone_id`, `start`, `end` (UTC instants), `lower_limit_ft`, "
                    "`upper_limit_ft` (null means the zone's own limit) and `source` (aup, uup or notam). "
                    "It names the `geometry_state_id` it was built for: when it differs from your geometry, "
                    "update the geometry first.\n\n"
                    "The layer also has `synced_at` (when PANSA was last read successfully) and `covered_until`. "
                    "**Up to `covered_until`** a scheduled zone without a window is not reserved. **After it, or "
                    "when it is null**, the activity of scheduled and inherited zones is unknown (e.g. PANSA could "
                    "not be read): show them as \"activity unknown\", never hide them. `covered_until` is the end of "
                    "the latest published AUP day (AUP days start at 06:00 UTC), at most 12 h after `synced_at`.\n\n"
                    "Whether a zone is active is computed on the device: `permanent` zones are active within "
                    "`valid_from`/`valid_to`, `scheduled` ones inside one of their windows, `inherited` ones "
                    "(e.g. ATZ 1 km and 6 km rings) inside a window of their parent zone (`parent_id`).",
    "response_model": GeozoneStateResponse,
    "responses": {
        200: { "description": "Status and links of both layers" },
        404: { "description": "Unsupported country or a country without geo-zones" },
        422: { "description": "A state id is not a hex string" },
        503: { "description": "The geo-zones of the country are not published yet" },
    }
}

GEOZONE_DETAILS = {
    "name": "Get GeoZone details",
    "summary": "Get GeoZone details",
    "description": "Descriptions and the contact of one zone of the map package, by its `id`.",
    "response_model": GeozoneDetails,
    "responses": {
        200: { "description": "Texts of the zone" },
        404: { "description": "No zone with this id on the map" },
    }
}
