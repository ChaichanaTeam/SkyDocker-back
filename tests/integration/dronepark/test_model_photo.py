from typing import Iterator

import httpx
import pytest
from httpx import Client

from tests.types import EndpointCreator, UserInfo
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


def test_new_model_has_no_photo(model: dict):
    assert model["photo_url"] is None, f"A model without a photo must have no photo_url: {model}"


PHOTOS = {
    "jpeg": (JPEG_PHOTO, "image/jpeg", ".jpg"),
    "png": (PNG_PHOTO, "image/png", ".png"),
    "webp": (WEBP_PHOTO, "image/webp", ".webp"),
}


@pytest.mark.parametrize("photo, content_type, ext", PHOTOS.values(), ids=PHOTOS.keys())
def test_set_photo(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator, model: dict,
    photo: bytes, content_type: str, ext: str,
):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], photo)
    assert r.status_code == 200, f"Photo was not stored: {r.text}"
    url = r.json()["photo_url"]
    assert url and url.endswith(ext), f"photo_url must point to the {ext} photo: {r.text}"
    assert "X-Amz-" not in url, f"The photo must be served directly, not by a presigned link: {url}"

    served = _public(url)
    assert served.status_code == 200, f"The photo must be readable without credentials: {served.status_code}"
    assert served.content == photo, "The photo must be stored as uploaded"
    assert served.headers.get("content-type") == content_type, f"Wrong type: {served.headers}"
    assert "immutable" in served.headers.get("cache-control", ""), f"The photo must be cacheable forever: {served.headers}"

    listed = next(m for m in drone_models(client, drone_owner, get_endpoint_link).json() if m["id"] == model["id"])
    assert listed["photo_url"] == url, f"The catalog must show the photo: {listed}"


def test_replace_photo(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict):
    first = set_model_photo(client, moderator, get_endpoint_link, model["id"], JPEG_PHOTO).json()["photo_url"]
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], PNG_PHOTO)
    assert r.status_code == 200, f"Photo was not replaced: {r.text}"
    second = r.json()["photo_url"]

    assert second != first, "A new photo must get a new address, the old one may be cached"
    assert _public(second).content == PNG_PHOTO, "The new photo must be served"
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
    "text": {"photo": b"not an image at all"},
    "pdf": {"photo": b"%PDF-1.7 " + b"\x00" * 64},
    "empty": {"photo": b""},
    "wrong field": {"photo": JPEG_PHOTO, "field": "file"},
}


@pytest.mark.parametrize("upload", INVALID_PHOTOS.values(), ids=INVALID_PHOTOS.keys())
def test_invalid_photo(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict, upload: dict):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], **upload)
    assert r.status_code == 422, f"Only a JPEG, PNG or WebP photo in the photo field is accepted: {r.text}"


def test_photo_too_large(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict):
    r = set_model_photo(client, moderator, get_endpoint_link, model["id"], JPEG_PHOTO + b"\x00" * (5 * 1024 * 1024))
    assert r.status_code == 413, f"A photo over 5 MB must be refused: {r.text}"


def test_delete_photo(client: Client, moderator: str, get_endpoint_link: EndpointCreator, model: dict):
    url = set_model_photo(client, moderator, get_endpoint_link, model["id"]).json()["photo_url"]

    r = delete_model_photo(client, moderator, get_endpoint_link, model["id"])
    assert r.status_code == 204, f"Photo was not removed: {r.text}"
    assert _public(url).status_code == 404, "The removed photo must be gone from the storage"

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
