import asyncio
import gzip
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError
from fakeredis import FakeAsyncRedis

from backend_src.cache import get_geometry_pointer
from backend_src.db import Queries
from backend_src.publish import release
from backend_src.publish.constants import GEOMETRY_HISTORY
from backend_src.storage import StoredObject, geometry_diff_key, geometry_key, geometry_manifest_key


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
    """Publishes packages of one country whose content is set by the test."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.storage = _MemoryStorage()
        self.redis = FakeAsyncRedis()
        self.version = "v0"
        country = SimpleNamespace(id=1, country_tag="PL")

        async def countries(db):
            return [country]

        async def build(country, db):
            features = [{"type": "Feature", "geometry": None, "properties": {"id": 1, "version": self.version}}]
            return {"type": "FeatureCollection", "country": "PL", "lod_version": 1, "state_id": self.version, "features": features}

        monkeypatch.setattr(Queries.Country, "get_with_geo_zones", countries)
        monkeypatch.setattr(release, "build_geometry_package", build)

    def publish(self, version: str):
        self.version = version
        return asyncio.run(release.publish_geometry(None, self.redis, self.storage))  # type: ignore[arg-type]

    def manifest(self) -> dict:
        return json.loads(self.storage.objects[geometry_manifest_key("PL")][0])

    def pointer(self):
        return asyncio.run(get_geometry_pointer(self.redis, "PL"))


@pytest.fixture
def scenario(monkeypatch: pytest.MonkeyPatch) -> _Scenario:
    return _Scenario(monkeypatch)


def test_first_publish_stores_the_full_package(scenario: _Scenario):
    report = scenario.publish("v1")

    assert (report.published, report.diffs) == (1, 0), "The first version has nothing to diff from"
    assert scenario.storage.package(geometry_key("PL", "v1"))["state_id"] == "v1", "The full package must be stored"
    assert scenario.storage.objects[geometry_key("PL", "v1")][1]["content_encoding"] == "gzip", (
        "Packages must be served with Content-Encoding gzip"
    )
    assert scenario.pointer() == {"current": "v1", "history": ["v1"]}, "Redis must point to the new version"


def test_unchanged_package_writes_nothing(scenario: _Scenario):
    scenario.publish("v1")
    puts = scenario.storage.puts

    report = scenario.publish("v1")

    assert (report.published, report.unchanged) == (0, 1), "The same content must not make a new version"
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
    assert set(scenario.storage.objects) == expected, "Only kept packages and diffs to the current version must remain"


def test_a_returning_version_is_kept_once(scenario: _Scenario):
    for version in ("v1", "v2", "v1"):
        scenario.publish(version)

    assert scenario.manifest() == {"current": "v1", "history": ["v2", "v1"]}, "A version that came back must not repeat"
    assert set(scenario.storage.objects) == {
        geometry_manifest_key("PL"), geometry_key("PL", "v1"), geometry_key("PL", "v2"), geometry_diff_key("PL", "v2", "v1"),
    }, "Only the diff from v2 to the current v1 must remain"
