import pytest
from httpx import Client

from tests.types import EndpointCreator, UserInfo
from tests.utils.behavioural.dronepark_behaviour import (
    add_drone, catalog_model, create_model, custom_model, delete_drone, delete_model, drone_body, drone_models,
    remove_custom_drone,
)


@pytest.mark.parametrize("category", ["open", "specific", "certified"])
def test_create_model(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator, category: str
):
    body = catalog_model(manufacturer="  Test Aero ", category=category)
    r = create_model(client, moderator, get_endpoint_link, body)
    assert r.status_code == 201, f"Model was not added to the catalog: {r.text}"
    model = r.json()

    try:
        assert model["is_model_verified"], f"A model the moderator adds is checked: {r.text}"
        assert model["manufacturer"] == "Test Aero", f"Spaces around the name must be cut: {r.text}"
        expected = {**body, "manufacturer": "Test Aero"}
        assert {field: model[field] for field in expected} == expected, f"The model must keep the passed values: {r.text}"

        listed = {listed["id"] for listed in drone_models(client, drone_owner, get_endpoint_link).json()}
        assert model["id"] in listed, "The added model must be in the catalog"
    finally:
        delete_model(client, moderator, get_endpoint_link, model["id"])


def test_pilot_chooses_created_model(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator
):
    model = create_model(client, moderator, get_endpoint_link, catalog_model(mtom=600)).json()

    try:
        r = add_drone(client, drone_owner, get_endpoint_link, drone_body(model["id"], category="c1"))
        assert r.status_code == 201, f"A pilot must be able to choose the added model: {r.text}"
        assert r.json()["model"]["id"] == model["id"], f"The drone must use the added model: {r.text}"
        delete_drone(client, drone_owner, get_endpoint_link, r.json()["id"])
    finally:
        delete_model(client, moderator, get_endpoint_link, model["id"])


INVALID_MODELS = {
    "unknown category": catalog_model(category="unknown"),
    "no category": {field: value for field, value in catalog_model().items() if field != "category"},
    "no mtom": {field: value for field, value in catalog_model().items() if field != "mtom"},
    "mtom over 25 kg": catalog_model(mtom=25_001),
    "zero speed": catalog_model(speed=0),
    "negative range": catalog_model(max_range=-1),
    "blank model name": catalog_model(model_name="   "),
}


@pytest.mark.parametrize("body", INVALID_MODELS.values(), ids=INVALID_MODELS.keys())
def test_invalid_model(client: Client, moderator: str, get_endpoint_link: EndpointCreator, body: dict):
    r = create_model(client, moderator, get_endpoint_link, body)
    assert r.status_code == 422, f"An invalid model must be refused: {r.text}"


def test_model_in_catalog(client: Client, drone_catalog: dict, moderator: str, get_endpoint_link: EndpointCreator):
    air = drone_catalog["DJI Air 3"]

    # case, spaces and dashes do not make it another model
    r = create_model(client, moderator, get_endpoint_link, catalog_model(manufacturer="dji", model_name="AIR-3"))
    assert r.status_code == 409, f"A second DJI Air 3 must be refused: {r.text}"
    assert r.json()["detail"]["model_id"] == air["id"], f"The catalog model must be returned: {r.text}"


def test_model_added_twice(client: Client, moderator: str, get_endpoint_link: EndpointCreator):
    body = catalog_model()
    model = create_model(client, moderator, get_endpoint_link, body).json()

    try:
        r = create_model(client, moderator, get_endpoint_link, {**body, "model_name": body["model_name"].upper()})
        assert r.status_code == 409, f"The same model must not be added twice: {r.text}"
        assert r.json()["detail"]["model_id"] == model["id"], f"The added model must be returned: {r.text}"
    finally:
        delete_model(client, moderator, get_endpoint_link, model["id"])


def test_model_waiting_for_review(
    client: Client, drone_owner: UserInfo, moderator: str, get_endpoint_link: EndpointCreator
):
    typed_in = custom_model()
    other_spelling = {**typed_in, "manufacturer": "test_aero", "model_name": typed_in["model_name"].lower()}
    drones = [
        add_drone(client, drone_owner, get_endpoint_link, drone_body(custom_model=model)).json()
        for model in (typed_in, other_spelling)
    ]

    try:
        r = create_model(client, moderator, get_endpoint_link, catalog_model(**typed_in))
        assert r.status_code == 409, f"A model pilots typed in must be approved, not added again: {r.text}"
        assert r.json()["detail"]["unverified_model_ids"] == [drone["model"]["id"] for drone in drones], \
            f"Every typed-in model with the name must be returned: {r.text}"
    finally:
        for drone in drones:
            remove_custom_drone(client, drone_owner, get_endpoint_link, drone, moderator)
