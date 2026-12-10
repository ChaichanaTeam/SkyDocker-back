import asyncio
import gzip
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError
from fakeredis import FakeAsyncRedis

from backend_src.cache import get_activity_pointer, get_geometry_pointer
from backend_src.db import Queries
from backend_src.publish import release
from backend_src.publish.constants import ACTIVITY_HISTORY, GEOMETRY_HISTORY
from backend_src.storage import (
    StoredObject, activity_key, activity_prefix, geometry_diff_key, geometry_key, geometry_manifest_key, geometry_prefix,
)


class _MemoryStorage:
    """The part of Storage the release uses, kept in a dict."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, dict]] = {}
        self.puts = 0

    async def put_object(self, bucket, key, body, content_type, content_encoding=None):
        self.objects[key] = (body, {"content_type": content_type, "content_encoding": content_encoding})
        self.puts += 1

    async def get_object(self, bucket, key):
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return self.objects[key][0]

    async def list_objects(self, bucket, prefix):
        now = datetime.now(timezone.utc)
        return [StoredObject(key, len(body), now) for key, (body, _) in self.objects.items() if key.startswith(prefix)]

    async def delete_objects(self, bucket, keys):
        for key in keys:
            self.objects.pop(key, None)

    def package(self, key: str) -> dict:
        return json.loads(gzip.decompress(self.objects[key][0]))


class _Scenario:
    """Publishes both layers of one country; the test sets the geometry version and the windows."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.storage = _MemoryStorage()
        self.redis = FakeAsyncRedis()
        self.version = "v0"
        self.windows = "w0"
        country = SimpleNamespace(id=1, country_tag="PL")

        async def countries(db):
            return [country]

        async def build(country, db):
            features = [{"type": "Feature", "geometry": None, "properties": {"id": 1, "version": self.version}}]
            return {"type": "FeatureCollection", "country": "PL", "lod_version": 1, "state_id": self.version, "features": features}

        async def build_activity(country, geometry_state_id, db):
            return {
                "type": "ActivityLayer", "country": "PL", "geometry_state_id": geometry_state_id,
                "state_id": f"{geometry_state_id}+{self.windows}", "windows": [],
            }

        monkeypatch.setattr(Queries.Country, "get_with_geo_zones", countries)
        monkeypatch.setattr(release, "build_geometry_package", build)
        monkeypatch.setattr(release, "build_activity_package", build_activity)

    def publish(self, version: str, windows: str = "w0"):
        self.version, self.windows = version, windows
        return asyncio.run(release.publish_layers(None, self.redis, self.storage))  # type: ignore[arg-type]

    def manifest(self) -> dict:
        return json.loads(self.storage.objects[geometry_manifest_key("PL")][0])

    def pointer(self):
        return asyncio.run(get_geometry_pointer(self.redis, "PL"))

    def activity_pointer(self):
        return asyncio.run(get_activity_pointer(self.redis, "PL"))

    def keys(self, prefix: str) -> set[str]:
        return {key for key in self.storage.objects if key.startswith(prefix)}


@pytest.fixture
def scenario(monkeypatch: pytest.MonkeyPatch) -> _Scenario:
    return _Scenario(monkeypatch)


def test_first_publish_stores_the_full_package(scenario: _Scenario):
    report = scenario.publish("v1")

    assert (report.geometry_published, report.diffs) == (1, 0), "The first version has nothing to diff from"
    assert scenario.storage.package(geometry_key("PL", "v1"))["state_id"] == "v1", "The full package must be stored"
    assert scenario.storage.objects[geometry_key("PL", "v1")][1]["content_encoding"] == "gzip", (
        "Packages must be served with Content-Encoding gzip"
    )
    assert scenario.pointer() == {"current": "v1", "history": ["v1"]}, "Redis must point to the new version"


def test_unchanged_package_writes_nothing(scenario: _Scenario):
    scenario.publish("v1")
    puts = scenario.storage.puts

    report = scenario.publish("v1")

    assert (report.geometry_unchanged, report.activity_unchanged) == (1, 1), "The same content must not make a new version"
    assert scenario.storage.puts == puts, "Nothing must be written when the version did not change"


def test_unchanged_package_restores_a_lost_pointer(scenario: _Scenario):
    scenario.publish("v1")
    asyncio.run(scenario.redis.flushall())

    scenario.publish("v1")

    assert scenario.pointer() == {"current": "v1", "history": ["v1"]}, "A pointer lost by Redis must be written again"


def test_new_version_gets_a_diff_from_the_previous_one(scenario: _Scenario):
    scenario.publish("v1")
    report = scenario.publish("v2")

    diff = scenario.storage.package(geometry_diff_key("PL", "v1", "v2"))
    assert report.diffs == 1, "One earlier version means one diff"
    assert [feature["properties"]["version"] for feature in diff["update"]] == ["v2"], "The diff must carry the change"
    assert scenario.manifest() == {"current": "v2", "history": ["v1", "v2"]}, "The manifest must list both versions"


def test_history_is_limited_and_old_objects_are_deleted(scenario: _Scenario):
    versions = [f"v{number}" for number in range(1, GEOMETRY_HISTORY + 2)]
    for version in versions:
        scenario.publish(version)

    current = versions[-1]
    kept = versions[-GEOMETRY_HISTORY:]
    expected = {geometry_manifest_key("PL")}
    expected |= {geometry_key("PL", version) for version in kept}
    expected |= {geometry_diff_key("PL", version, current) for version in kept if version != current}

    assert scenario.manifest() == {"current": current, "history": kept}, f"Only the last {GEOMETRY_HISTORY} versions must be kept"
    assert scenario.keys(geometry_prefix("PL")) == expected, "Only kept packages and diffs to the current version must remain"


def test_a_returning_version_is_kept_once(scenario: _Scenario):
    for version in ("v1", "v2", "v1"):
        scenario.publish(version)

    assert scenario.manifest() == {"current": "v1", "history": ["v2", "v1"]}, "A version that came back must not repeat"
    assert scenario.keys(geometry_prefix("PL")) == {
        geometry_manifest_key("PL"), geometry_key("PL", "v1"), geometry_key("PL", "v2"), geometry_diff_key("PL", "v2", "v1"),
    }, "Only the diff from v2 to the current v1 must remain"


def test_activity_is_published_for_the_current_geometry(scenario: _Scenario):
    scenario.publish("v1")

    package = scenario.storage.package(activity_key("PL", "v1+w0"))
    assert package["geometry_state_id"] == "v1", "The activity layer must be built for the current geometry"
    assert scenario.activity_pointer() == {"current": "v1+w0", "geometry_state_id": "v1", "history": ["v1+w0"]}, (
        "Redis must point to the activity version and the geometry it belongs to"
    )


def test_changed_windows_publish_only_activity(scenario: _Scenario):
    scenario.publish("v1")
    report = scenario.publish("v1", windows="w1")

    assert (report.geometry_unchanged, report.activity_published) == (1, 1), "Only the activity layer must change"
    assert scenario.activity_pointer()["current"] == "v1+w1", "Redis must point to the new activity version"


def test_changed_geometry_republishes_activity(scenario: _Scenario):
    scenario.publish("v1")
    report = scenario.publish("v2")

    assert report.activity_published == 1, "A new geometry must give a new activity version even with the same windows"
    assert scenario.activity_pointer()["geometry_state_id"] == "v2", "Activity must follow the current geometry"


def test_only_recent_activity_versions_are_kept(scenario: _Scenario):
    windows = [f"w{number}" for number in range(ACTIVITY_HISTORY + 2)]
    for version in windows:
        scenario.publish("v1", windows=version)

    kept = {activity_key("PL", f"v1+{version}") for version in windows[-ACTIVITY_HISTORY:]}
    assert scenario.keys(activity_prefix("PL")) == kept | {f"{activity_prefix('PL')}manifest.json"}, (
        f"Only the last {ACTIVITY_HISTORY} activity versions must be kept"
    )
