import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from backend_src.models import GeoZoneActivityMode, GeoZoneType
from backend_src.publish.constants import LOD_MAX_ZOOM, LOD_MIN_ZOOM
from backend_src.publish.geometry import build_features, state_id
from backend_src.publish.lod import min_zoom, severity


def _row(zone_id: int, zone_type: GeoZoneType = GeoZoneType.DRA_RL, **changes) -> SimpleNamespace:
    values = dict(
        id=zone_id, parent_id=None, type=zone_type, tag=f"ZONE{zone_id}", lower_limit_ft=0, upper_limit_ft=400,
        valid_from=None, valid_to=None, activity_mode=GeoZoneActivityMode.PERMANENT,
        geometry=json.dumps({"type": "Polygon", "coordinates": [[[19.0, 52.0], [19.1, 52.0], [19.1, 52.1], [19.0, 52.0]]]}),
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
        "valid_from", "valid_to", "activity_mode", "lod", "severity",
    }, "The package must not carry descriptions or time-dependent fields"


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
