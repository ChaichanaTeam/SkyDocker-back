import httpx
import pytest
from httpx import Client

from tests.types import EndpointCreator
from tests.utils.behavioural.geozone_behaviour import geozone_details, geozone_state


@pytest.fixture(scope="module")
def published(client: Client, get_endpoint_link: EndpointCreator) -> dict:
    """Links of a first call; the worker must have published Poland already."""
    r = geozone_state(client, get_endpoint_link, "PL")
    if r.status_code == 503:
        pytest.skip("Poland is not published yet, run `python -m backend_src.worker run publish`")
    assert r.status_code == 200, f"The layer links were not given: {r.text}"
    return r.json()


def _download(url: str) -> dict:
    r = httpx.get(url)
    assert r.status_code == 200, f"The package link does not download: {r.status_code}"
    assert r.headers.get("content-encoding") == "gzip", f"Packages must be gzip-encoded: {r.headers}"
    return r.json()


def test_first_call_links_both_layers_in_full(published: dict):
    assert published["geometry"]["status"] == "full", f"Without an id the whole geometry is needed: {published}"
    assert published["activity"]["status"] == "full", f"Without an id the whole activity layer is needed: {published}"
    assert published["expires_in"] > 0, f"The links must say how long they are valid: {published}"


def test_links_download_the_announced_versions(published: dict):
    geometry = _download(published["geometry"]["url"])
    activity = _download(published["activity"]["url"])

    assert geometry["state_id"] == published["geometry"]["state_id"], "The geometry link must lead to the current version"
    assert activity["state_id"] == published["activity"]["state_id"], "The activity link must lead to the current version"
    assert activity["geometry_state_id"] == geometry["state_id"], "Activity must be built for the current geometry"


def test_current_ids_are_up_to_date(client: Client, get_endpoint_link: EndpointCreator, published: dict):
    r = geozone_state(
        client, get_endpoint_link, "PL", published["geometry"]["state_id"], published["activity"]["state_id"],
    )

    body = r.json()
    assert r.status_code == 200, f"The layer links were not given: {r.text}"
    assert (body["geometry"]["status"], body["geometry"]["url"]) == ("up_to_date", None), f"Geometry is current: {r.text}"
    assert (body["activity"]["status"], body["activity"]["url"]) == ("up_to_date", None), f"Activity is current: {r.text}"


def test_unknown_geometry_id_gets_the_full_layer(client: Client, get_endpoint_link: EndpointCreator, published: dict):
    r = geozone_state(client, get_endpoint_link, "PL", "0" * 64)
    assert r.json()["geometry"]["status"] == "full", f"An unknown version cannot be diffed: {r.text}"


def test_state_id_must_be_hex(client: Client, get_endpoint_link: EndpointCreator):
    r = geozone_state(client, get_endpoint_link, "PL", "../manifest")
    assert r.status_code == 422, f"A state id is a hex hash, anything else must be refused: {r.text}"


def test_unsupported_country(client: Client, get_endpoint_link: EndpointCreator):
    r = geozone_state(client, get_endpoint_link, "DE")
    assert r.status_code == 404, f"A country without geo-zones must not be found: {r.text}"


def test_details_of_a_zone_from_the_package(client: Client, get_endpoint_link: EndpointCreator, published: dict):
    feature = _download(published["geometry"]["url"])["features"][0]

    r = geozone_details(client, get_endpoint_link, feature["properties"]["id"])
    assert r.status_code == 200, f"Details of a zone on the map must be given: {r.text}"
    assert r.json()["tag"] == feature["properties"]["tag"], f"The details must belong to the zone asked for: {r.text}"


def test_details_of_an_unknown_zone(client: Client, get_endpoint_link: EndpointCreator):
    r = geozone_details(client, get_endpoint_link, 2**62)
    assert r.status_code == 404, f"An unknown zone must not be found: {r.text}"
