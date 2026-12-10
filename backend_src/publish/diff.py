from typing import Any

from .constants import LOD_VERSION
from .geometry import canonical_bytes


Feature = dict[str, Any]


def build_diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Zones to add, update and remove to turn the package ``old`` into ``new``, matched by zone id."""
    old_by_id = _by_id(old["features"])
    new_by_id = _by_id(new["features"])

    return {
        "type": "GeometryDiff",
        "country": new["country"],
        "lod_version": LOD_VERSION,
        "from": old["state_id"],
        "to": new["state_id"],
        "add": [feature for zone_id, feature in new_by_id.items() if zone_id not in old_by_id],
        "update": [
            feature for zone_id, feature in new_by_id.items()
            if zone_id in old_by_id and canonical_bytes(feature) != canonical_bytes(old_by_id[zone_id])
        ],
        "remove": [zone_id for zone_id in old_by_id if zone_id not in new_by_id],
    }


def apply_diff(features: list[Feature], diff: dict[str, Any]) -> list[Feature]:
    """What a client does with a diff; the result is sorted by zone id like a full package."""
    by_id = _by_id(features)
    for zone_id in diff["remove"]:
        by_id.pop(zone_id, None)
    for feature in [*diff["add"], *diff["update"]]:
        by_id[feature["properties"]["id"]] = feature

    return [by_id[zone_id] for zone_id in sorted(by_id)]


def _by_id(features: list[Feature]) -> dict[int, Feature]:
    return {feature["properties"]["id"]: feature for feature in features}
