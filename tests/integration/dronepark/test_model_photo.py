from typing import Iterator

import httpx
import pytest
from httpx import Client

from tests.types import EndpointCreator, UserInfo
from tests.utils import images
from tests.utils.behavioural.dronepark_behaviour import (
    JPEG_PHOTO, PNG_PHOTO, WEBP_PHOTO,
    add_drone, catalog_model, create_model, delete_drone, delete_model, delete_model_photo, drone_body, drone_models,
    own_drone, remove_custom_drone, set_model_photo,
)


@pytest.fixture
def model(client: Client, moderator: str, get_endpoint_link: EndpointCreator) -> Iterator[dict]:
    """A fresh catalog model, deleted with its photo afterwards."""
    r = create_model(client, moderator, get_endpoint_link, catalog_model())
    assert r.status_code == 201, f"Model was not added to the catalog: {r.text}"
    yield r.json()
    delete_model(client, moderator, get_endpoint_link, r.json()["id"])


def _public(url: str) -> httpx.Response:
    # No token and no signature: the photo must be served to anyone
    return httpx.get(url)


def _assert_generic(url: str | None) -> None:
    assert url and url.endswith("/catalog/defaults/generic.webp"), f"A model without a photo must show the generic one: {url}"
    assert "X-Amz-" not in url, f"The generic photo must be served directly, not by a presigned link: {url}"

    served = _public(url)
    assert served.status_code == 200, f"storage-init must upload the generic photo: {served.status_code}"
    assert served.headers.get("content-type") == "image/webp", f"Wrong type: {served.headers}"
    stored = images.read(served.content)
    assert (stored.format, stored.size) == ("WEBP", (512, 512)), f"The generic photo must be a 512x512 WebP: {stored.format} {stored.size}"


def test_new_model_has_generic_photo(model: dict):
    _assert_generic(model["photo_url"])


def test_custom_drone_has_generic_photo(client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator):
    r = add_drone(client, drone_owner, get_endpoint_link, drone_body())
    assert r.status_code == 201, f"Drone with its own model was not added: {r.text}"
    drone = r.json()

    try:
        _assert_generic(drone["model"]["photo_url"])
        stored = own_drone(client, drone_owner, get_endpoint_link, drone["id"]).json()
        _assert_generic(stored["model"]["photo_url"])
    finally:
        remove_custom_drone(client, drone_owner, get_endpoint_link, drone, moderator)


PHOTOS = {"jpeg": JPEG_PHOTO, "png": PNG_PHOTO, "webp": WEBP_PHOTO}


@pytest.mark.parametrize("photo", PHOTOS.values(), ids=PHOTOS.keys())
def test_set_photo(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator, model: dict, photo: bytes,
):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], photo)
    assert r.status_code == 200, f"Photo was not stored: {r.text}"
    url = r.json()["photo_url"]
    assert url and url.endswith(".webp"), f"Every photo must be stored as WebP: {r.text}"
    assert "X-Amz-" not in url, f"The photo must be served directly, not by a presigned link: {url}"

    served = _public(url)
    assert served.status_code == 200, f"The photo must be readable without credentials: {served.status_code}"
    assert served.headers.get("content-type") == "image/webp", f"Wrong type: {served.headers}"
    stored = images.read(served.content)
    assert (stored.format, stored.size) == ("WEBP", (512, 512)), f"The photo must be a 512x512 WebP: {stored.format} {stored.size}"
    assert "immutable" in served.headers.get("cache-control", ""), f"The photo must be cacheable forever: {served.headers}"

    listed = next(m for m in drone_models(client, drone_owner, get_endpoint_link).json() if m["id"] == model["id"])
    assert listed["photo_url"] == url, f"The catalog must show the photo: {listed}"


def test_replace_photo(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict):
    first = set_model_photo(client, moderator, get_endpoint_link, model["id"], JPEG_PHOTO).json()["photo_url"]
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], PNG_PHOTO)
    assert r.status_code == 200, f"Photo was not replaced: {r.text}"
    second = r.json()["photo_url"]

    assert second != first, "A new photo must get a new address, the old one may be cached"
    red, green, blue, *_ = images.read(_public(second).content).convert("RGB").getpixel((256, 256))
    assert blue > 150 and red < 100, f"The new, blue photo must be served: {(red, green, blue)}"
    assert _public(first).status_code == 404, "The replaced photo must be removed from the storage"


def test_pilot_drone_shows_photo(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator, model: dict
):
    url = set_model_photo(client, moderator, get_endpoint_link, model["id"]).json()["photo_url"]
    r = add_drone(client, drone_owner, get_endpoint_link, drone_body(model["id"], category="c1"))
    assert r.status_code == 201, f"Drone was not added: {r.text}"

    try:
        drone = own_drone(client, drone_owner, get_endpoint_link, r.json()["id"]).json()
        assert drone["model"]["photo_url"] == url, f"The pilot's drone must show its model's photo: {drone}"
    finally:
        delete_drone(client, drone_owner, get_endpoint_link, r.json()["id"])


INVALID_PHOTOS = {
    "text": ({"photo": b"not an image at all"}, "drone_model.unsupported_photo"),
    "pdf": ({"photo": b"%PDF-1.7 " + b"\x00" * 64}, "drone_model.unsupported_photo"),
    "empty": ({"photo": b""}, "drone_model.unsupported_photo"),
    "wrong field": ({"photo": JPEG_PHOTO, "field": "file"}, "drone_model.photo_missing"),
    "damaged": ({"photo": images.broken_photo()}, "drone_model.unreadable_photo"),
    "under 256 px": ({"photo": images.photo("PNG", (255, 200))}, "drone_model.photo_too_small"),
    "over 40 megapixels": ({"photo": images.huge_photo()}, "drone_model.photo_too_large"),
}


@pytest.mark.parametrize("upload, error", INVALID_PHOTOS.values(), ids=INVALID_PHOTOS.keys())
def test_invalid_photo(
    client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict, upload: dict, error: str,
):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], **upload)
    assert r.status_code == 422, f"The photo must be refused: {r.text}"
    assert r.json()["detail"][0]["type"] == error, f"Wrong reason: {r.text}"


def test_photo_too_large(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], JPEG_PHOTO + b"\x00" * (5 * 1024 * 1024))
    assert r.status_code == 413, f"A photo over 5 MB must be refused: {r.text}"


def test_delete_photo(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator, model: dict,
):
    url = set_model_photo(client, moderator, get_endpoint_link, model["id"]).json()["photo_url"]

    r = delete_model_photo(client, moderator, get_endpoint_link, model["id"])
    assert r.status_code == 204, f"Photo was not removed: {r.text}"
    assert _public(url).status_code == 404, "The removed photo must be gone from the storage"
    listed = next(m for m in drone_models(client, drone_owner, get_endpoint_link).json() if m["id"] == model["id"])
    _assert_generic(listed["photo_url"])

    r = delete_model_photo(client, moderator, get_endpoint_link, model["id"])
    assert r.status_code == 204, f"Removing a missing photo must succeed: {r.text}"


def test_delete_model_removes_photo(client: Client, moderator: str, get_endpoint_link: EndpointCreator):
    model = create_model(client, moderator, get_endpoint_link, catalog_model()).json()
    url = set_model_photo(client, moderator, get_endpoint_link, model["id"]).json()["photo_url"]

    r = delete_model(client, moderator, get_endpoint_link, model["id"])
    assert r.status_code == 200, f"Model was not deleted: {r.text}"
    assert _public(url).status_code == 404, "A deleted model must not leave its photo behind"


def test_photo_of_missing_model(client: Client, moderator: str, get_endpoint_link: EndpointCreator):
    assert set_model_photo(client, moderator, get_endpoint_link, 2**31 - 1).status_code == 404
    assert delete_model_photo(client, moderator, get_endpoint_link, 2**31 - 1).status_code == 404


def test_photo_of_typed_in_model(client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator):
    r = add_drone(client, drone_owner, get_endpoint_link, drone_body())
    assert r.status_code == 201, f"Drone with its own model was not added: {r.text}"
    drone = r.json()

    try:
        r = set_model_photo(client, moderator, get_endpoint_link, drone["model"]["id"])
        assert r.status_code == 409, f"A model waiting for review must not get a photo: {r.text}"
        r = delete_model_photo(client, moderator, get_endpoint_link, drone["model"]["id"])
        assert r.status_code == 409, f"A model waiting for review has no photo to remove: {r.text}"
    finally:
        remove_custom_drone(client, drone_owner, get_endpoint_link, drone, moderator)
