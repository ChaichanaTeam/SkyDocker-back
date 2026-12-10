import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from backend_src.models import GeoZoneActivityMode, GeoZoneType
from backend_src.publish.constants import LOD_MAX_ZOOM, LOD_MIN_ZOOM
from backend_src.publish.geometry import build_features, state_id
from backend_src.publish.lod import band_tolerance, bands_for, min_zoom, severity


_FULL = {"type": "Polygon", "coordinates": [[[19.0, 52.0], [19.05, 51.99], [19.1, 52.0], [19.1, 52.1], [19.0, 52.0]]]}
_SIMPLE = {"type": "Polygon", "coordinates": [[[19.0, 52.0], [19.1, 52.0], [19.1, 52.1], [19.0, 52.0]]]}


def _row(zone_id: int, zone_type: GeoZoneType = GeoZoneType.DRA_RL, **changes) -> SimpleNamespace:
    values = dict(
        id=zone_id, parent_id=None, type=zone_type, tag=f"ZONE{zone_id}", lower_limit_ft=0, upper_limit_ft=400,
        valid_from=None, valid_to=None, activity_mode=GeoZoneActivityMode.PERMANENT,
        geometry=json.dumps(_FULL), band_6=json.dumps(_SIMPLE), band_8=json.dumps(_SIMPLE), band_10=json.dumps(_SIMPLE),
        min_lon=19.0, min_lat=51.99, max_lon=19.1, max_lat=52.1, area_m2=75_000_000.4,
        diagonal_m=15_000.0, center_lat=52.0,
    )
    values.update(changes)
    return SimpleNamespace(**values)


def test_severity_follows_enum_order():
    expected = {
        GeoZoneType.DRA_P: 8, GeoZoneType.DRA_R: 7, GeoZoneType.DRA_RH: 6, GeoZoneType.DRA_RM: 5,
        GeoZoneType.DRA_RL: 4, GeoZoneType.DRA_T: 3, GeoZoneType.DRA_U: 2, GeoZoneType.DRA_I: 1,
    }
    assert {zone_type: severity(zone_type) for zone_type in expected} == expected, "The agreed severity scale changed"


def test_min_zoom_of_a_half_city_zone():
    assert min_zoom(15_000, 52.0, GeoZoneType.DRA_I) == 7, "A 15 km zone at 52°N must appear from zoom 7"


def test_min_zoom_is_clamped():
    assert min_zoom(2_000_000, 52.0, GeoZoneType.DRA_I) == LOD_MIN_ZOOM, "A huge zone must not go below the min zoom"
    assert min_zoom(10, 52.0, GeoZoneType.DRA_I) == LOD_MAX_ZOOM, "A tiny zone must be visible from the max zoom"
    assert min_zoom(0, 52.0, GeoZoneType.DRA_I) == LOD_MAX_ZOOM, "A degenerate zone must be visible from the max zoom"


def test_strict_zones_appear_earlier():
    mild = min_zoom(500, 52.0, GeoZoneType.DRA_I)
    assert min_zoom(500, 52.0, GeoZoneType.DRA_R) == mild - 1, "dra_r must appear one zoom level earlier"
    assert min_zoom(500, 52.0, GeoZoneType.DRA_P) == mild - 2, "dra_p must appear two zoom levels earlier"


def test_unknown_zones_are_not_sent():
    features = build_features([_row(1), _row(2, GeoZoneType.UNKNOWN)])
    assert [feature["properties"]["id"] for feature in features] == [1], "Zones of unknown type must stay on the backend"


def test_features_hold_only_visual_properties():
    properties = build_features([_row(1)])[0]["properties"]
    assert set(properties) == {
        "id", "parent_id", "type", "tag", "lower_limit_ft", "upper_limit_ft",
        "valid_from", "valid_to", "activity_mode", "lod", "severity", "bbox", "area_m2",
    }, "The package must not carry descriptions or time-dependent fields"


def test_bbox_and_area():
    properties = build_features([_row(1)])[0]["properties"]
    assert properties["bbox"] == [19.0, 51.99, 19.1, 52.1], "The bbox must be [min_lon, min_lat, max_lon, max_lat]"
    assert properties["area_m2"] == 75_000_000, "The area must be whole square metres"


def test_band_tolerance_is_one_pixel():
    assert round(band_tolerance(6)) == 2446, "The z6 band must be simplified with 1 px at zoom 6 in Web Mercator metres"
    assert band_tolerance(8) == band_tolerance(6) / 4, "Every zoom level halves the tolerance"


def test_bands_start_at_the_zone_lod():
    assert bands_for(6) == bands_for(7) == [6, 8, 10], "A zone from zoom 6 or 7 is drawn in every band"
    assert bands_for(8) == bands_for(9) == [8, 10], "A zone from zoom 8 or 9 skips the z6 band"
    assert bands_for(10) == bands_for(11) == [10], "A zone from zoom 10 or 11 gets only the z10 band"
    assert bands_for(12) == [], "A zone from zoom 12 is always drawn in full"


def test_feature_holds_simplified_bands_from_its_lod():
    feature = build_features([_row(1, diagonal_m=15_000.0)])[0]  # lod 7
    assert feature["properties"]["lod"] == 7, "The test zone must start at zoom 7"
    assert feature["geometry_lod"] == {"6": _SIMPLE, "8": _SIMPLE, "10": _SIMPLE}, "Every band from the lod must be sent"
    assert feature["geometry"] == _FULL, "The full geometry must stay in geometry"

    small = build_features([_row(1, diagonal_m=100.0)])[0]  # lod 12
    assert small["geometry_lod"] == {}, "A zone drawn only from zoom 12 needs no simplified bands"


def test_useless_and_failed_bands_are_left_out():
    rows = [_row(1, band_6=json.dumps(_FULL), band_8=None, band_10=json.dumps({"type": "Polygon", "coordinates": []}))]
    assert build_features(rows)[0]["geometry_lod"] == {}, (
        "A band with no fewer vertices, a missing one or an empty one must be left out, the client draws the full one"
    )


def test_multipolygon_bands_are_kept():
    multi = {"type": "MultiPolygon", "coordinates": [_SIMPLE["coordinates"]]}
    feature = build_features([_row(1, band_6=json.dumps(multi))])[0]
    assert feature["geometry_lod"]["6"] == multi, "A band of a repaired polygon may be a MultiPolygon"


def test_state_id_changes_with_a_band():
    other = {"type": "Polygon", "coordinates": [[[19.0, 52.0], [19.1, 52.0], [19.0, 52.1], [19.0, 52.0]]]}
    before = state_id("PL", build_features([_row(1)]))
    after = state_id("PL", build_features([_row(1, band_6=json.dumps(other))]))
    assert before != after, "A changed band must give another state_id"


def test_times_are_utc_with_z():
    moment = datetime(2026, 12, 6, 14, 0, tzinfo=timezone(timedelta(hours=1)))
    properties = build_features([_row(1, valid_from=moment)])[0]["properties"]
    assert properties["valid_from"] == "2026-12-06T13:00:00Z", "Times must be UTC instants ending with Z"


def test_state_id_does_not_depend_on_row_order():
    rows = [_row(1), _row(2), _row(3)]
    assert state_id("PL", build_features(rows)) == state_id("PL", build_features(rows[::-1])), (
        "The same zones in another order must give the same state_id"
    )


def test_state_id_changes_with_content():
    before = state_id("PL", build_features([_row(1), _row(2)]))
    after = state_id("PL", build_features([_row(1), _row(2, upper_limit_ft=500)]))
    assert before != after, "A changed zone must give another state_id"
    assert state_id("CZ", build_features([_row(1), _row(2)])) != before, "Another country must give another state_id"
