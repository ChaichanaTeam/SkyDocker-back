from typing import Optional
from httpx import Response, Client

from tests.types import UserInfo, EndpointCreator


def _auth(user: Optional[UserInfo]) -> dict[str, str]:
    if user is None:
        return {}

    return {"Authorization": f"{user['tokens']['type']} {user['tokens']['access_token']}"}


def country_at_point(
    client: Client, user: Optional[UserInfo], get_endpoint_link: EndpointCreator, point: tuple[float, float]
) -> Response:
    lon, lat = point
    request = {
        "url": get_endpoint_link("live", "geo-zone/country"),
        "headers": _auth(user),
        "params": {"lon": lon, "lat": lat}
    }
    r = client.get(**request)

    return r


def supported_countries(client: Client, user: Optional[UserInfo], get_endpoint_link: EndpointCreator) -> Response:
    request = {
        "url": get_endpoint_link("live", "geo-zone/country/supported"),
        "headers": _auth(user)
    }
    r = client.get(**request)

    return r


def geozone_state(
    client: Client, get_endpoint_link: EndpointCreator, country_tag: str,
    geometry_state_id: Optional[str] = None, activity_state_id: Optional[str] = None,
) -> Response:
    params = {"country_tag": country_tag}
    if geometry_state_id is not None:
        params["geometry_state_id"] = geometry_state_id
    if activity_state_id is not None:
        params["activity_state_id"] = activity_state_id

    return client.get(get_endpoint_link("v2", "geo-zone/"), params=params)


def geozone_details(client: Client, get_endpoint_link: EndpointCreator, zone_id: int) -> Response:
    return client.get(get_endpoint_link("v2", f"geo-zone/{zone_id}"))
