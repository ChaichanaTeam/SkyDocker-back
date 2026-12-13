from typing import Optional

import httpx
import pytest
from httpx import Client

from tests.types import EndpointCreator, UserInfo
from tests.utils import images
from tests.utils.behavioural.dronepark_behaviour import (
    add_drone, drone_body, drone_models, moderator_catalog, remove_custom_drone,
)


def test_catalog_is_sorted(client: Client, drone_owner: UserInfo, drone_catalog: dict, get_endpoint_link: EndpointCreator):
    r = drone_models(client, drone_owner, get_endpoint_link)
    assert r.status_code == 200, f"Catalog was not listed: {r.text}"

    models = r.json()
    assert all(model["is_model_verified"] for model in models), f"Catalog must hold only checked models: {r.text}"
    order = [(model["manufacturer"], model["model_name"]) for model in models]
    assert order == sorted(order), f"Catalog must be sorted by manufacturer and model: {order}"


def test_typed_in_model_is_not_listed(client: Client, drone_owner: UserInfo, drone_catalog: dict, get_endpoint_link: EndpointCreator,
    moderator_token: Optional[str],
):
    r = add_drone(client, drone_owner, get_endpoint_link, drone_body())
    assert r.status_code == 201, f"Drone with its own model was not added: {r.text}"
    drone = r.json()

    try:
        listed = {model["id"] for model in drone_models(client, drone_owner, get_endpoint_link).json()}
        assert drone["model"]["id"] not in listed, "A model a pilot typed in must not be in the catalog before a moderator checks it"
    finally:
        remove_custom_drone(client, drone_owner, get_endpoint_link, drone, moderator_token)


def test_without_token(client: Client, get_endpoint_link: EndpointCreator):
    r = drone_models(client, None, get_endpoint_link)
    assert r.status_code == 401, f"Catalog needs an access token: {r.text}"


@pytest.mark.parametrize("title", ["DJI Mini 4 Pro", "Autel EVO Lite+"])
def test_seeded_model_has_photo(drone_catalog: dict, title: str):
    url = drone_catalog[title]["photo_url"]
    assert url, f"The demo seed must give {title} its photo: {drone_catalog[title]}"

    r = httpx.get(url)
    assert r.status_code == 200, f"The seeded photo must be served: {r.status_code}"
    stored = images.read(r.content)
    assert (stored.format, stored.size) == ("WEBP", (512, 512)), f"The seed must convert the photo: {stored.format} {stored.size}"


def test_moderator_sees_the_same_catalog(
    client: Client, drone_owner: UserInfo, drone_catalog: dict, moderator: str, get_endpoint_link: EndpointCreator
):
    r = moderator_catalog(client, moderator, get_endpoint_link)
    assert r.status_code == 200, f"The moderator's catalog was not listed: {r.text}"
    assert r.json() == drone_models(client, drone_owner, get_endpoint_link).json(), \
        "The moderator must see the catalog the pilots see, photos included"
    assert any(model["photo_url"] for model in r.json()), f"Seeded photos must be listed: {r.text}"
