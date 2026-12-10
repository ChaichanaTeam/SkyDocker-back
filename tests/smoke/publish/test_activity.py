import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend_src.db import Queries
from backend_src.models import GeoZoneActivitySource, GeoZoneType
from backend_src.publish.activity import build_activity_package, build_windows


_START = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)


def _row(
    zone_id: int, hours: int = 0, lower_limit_ft=None, source=GeoZoneActivitySource.AUP, zone_type=GeoZoneType.DRA_R,
) -> SimpleNamespace:
    start = _START + timedelta(hours=hours)
    return SimpleNamespace(
        geo_zone_id=zone_id, zone_type=zone_type, start_at=start, ends_at=start + timedelta(hours=2),
        lower_limit_ft=lower_limit_ft, upper_limit_ft=None, source=source,
    )


def _package(
    monkeypatch: pytest.MonkeyPatch, rows: list, geometry_state_id: str = "g1", covered_until=_START + timedelta(hours=12),
) -> dict:
    async def windows(country_id, db):
        return rows

    monkeypatch.setattr(Queries.GeoZone, "get_package_windows", windows)
    country = SimpleNamespace(
        id=1, country_tag="PL", activity_synced_at=_START, activity_covered_until=covered_until,
    )
    return asyncio.run(build_activity_package(country, geometry_state_id, None))  # type: ignore[arg-type]


def test_windows_are_utc_instants():
    window = build_windows([_row(1)])[0]
    assert (window["start"], window["end"]) == ("2026-12-07T08:00:00Z", "2026-12-07T10:00:00Z"), (
        "Window times must be UTC instants ending with Z"
    )
    assert window["source"] == "aup", "The source must be the plain enum value"


def test_windows_of_unknown_zones_are_not_sent():
    windows = build_windows([_row(1), _row(2, zone_type=GeoZoneType.UNKNOWN)])
    assert [window["zone_id"] for window in windows] == [1], "Zones of unknown type are not in the geometry"


def test_windows_of_one_zone_with_the_same_start_have_a_stable_order():
    rows = [_row(1, lower_limit_ft=1000), _row(1), _row(1, source=GeoZoneActivitySource.NOTAM)]
    assert build_windows(rows) == build_windows(rows[::-1]), "Window order must not depend on the row order"


def test_state_id_does_not_depend_on_row_order(monkeypatch: pytest.MonkeyPatch):
    rows = [_row(1), _row(2, hours=3), _row(1, hours=5)]
    assert _package(monkeypatch, rows)["state_id"] == _package(monkeypatch, rows[::-1])["state_id"], (
        "The same windows in another order must give the same state_id"
    )


def test_state_id_follows_the_geometry_version(monkeypatch: pytest.MonkeyPatch):
    rows = [_row(1)]
    package = _package(monkeypatch, rows, "g1")

    assert package["geometry_state_id"] == "g1", "The layer must name the geometry version it was built for"
    assert _package(monkeypatch, rows, "g2")["state_id"] != package["state_id"], (
        "Another geometry version must give another activity version"
    )


def test_layer_tells_until_when_it_is_complete(monkeypatch: pytest.MonkeyPatch):
    package = _package(monkeypatch, [_row(1)])
    assert (package["synced_at"], package["covered_until"]) == ("2026-12-07T08:00:00Z", "2026-12-07T20:00:00Z"), (
        "The layer must say when PANSA was read and until when a missing window means not reserved"
    )


def test_never_synced_country_has_no_coverage(monkeypatch: pytest.MonkeyPatch):
    assert _package(monkeypatch, [], covered_until=None)["covered_until"] is None, (
        "Without a sync the activity of scheduled zones is unknown"
    )


def test_new_coverage_is_a_new_version(monkeypatch: pytest.MonkeyPatch):
    rows = [_row(1)]
    assert _package(monkeypatch, rows)["state_id"] != _package(monkeypatch, rows, covered_until=_START)["state_id"], (
        "A later coverage with the same windows must still reach the clients"
    )
