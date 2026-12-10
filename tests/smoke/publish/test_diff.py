from backend_src.publish.diff import apply_diff, build_diff


def _feature(zone_id: int, upper_limit_ft: int = 400) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [[[19.0, 52.0], [19.1, 52.0], [19.1, 52.1], [19.0, 52.0]]]},
        "properties": {"id": zone_id, "upper_limit_ft": upper_limit_ft},
    }


def _package(state_id: str, *features: dict) -> dict:
    return {"country": "PL", "state_id": state_id, "features": list(features)}


def test_diff_holds_only_changed_zones():
    old = _package("a", _feature(1), _feature(2), _feature(3))
    new = _package("b", _feature(1), _feature(2, upper_limit_ft=500), _feature(4))

    diff = build_diff(old, new)

    assert (diff["from"], diff["to"]) == ("a", "b"), "The diff must name the versions it connects"
    assert [feature["properties"]["id"] for feature in diff["add"]] == [4], "Only the new zone must be added"
    assert [feature["properties"]["id"] for feature in diff["update"]] == [2], "Only the changed zone must be updated"
    assert diff["remove"] == [3], "Only the dropped zone must be removed"


def test_applying_the_diff_gives_the_new_package():
    old = _package("a", _feature(1), _feature(2), _feature(3))
    new = _package("b", _feature(1), _feature(2, upper_limit_ft=500), _feature(4))

    assert apply_diff(old["features"], build_diff(old, new)) == new["features"], "A + diff(A, B) must equal B"


def test_equal_packages_give_an_empty_diff():
    package = _package("a", _feature(1), _feature(2))
    diff = build_diff(package, package)

    assert (diff["add"], diff["update"], diff["remove"]) == ([], [], []), "Equal packages must give an empty diff"
