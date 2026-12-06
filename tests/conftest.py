import os
from pathlib import Path
from typing import Iterator, Literal, Optional
import pytest
from httpx import Client, RequestError, get, ConnectError

from tests.types import PilotInfo, UserInfo, EndpointCreator
from tests import constants
from tests.utils import functional
from tests.utils.behavioural.registration_behaviour import registration_flow
from tests.utils.behavioural.checkin_behaviour import pilot_lifetime
from tests.utils.behavioural.geozone_behaviour import country_at_point
from tests.utils.behavioural.dronepark_behaviour import drone_models, seed_models
from tests.utils.behavioural.moderator_behaviour import moderator_login
from tests.config import Config


TESTS_ROOT = Path(__file__).parent
SUITES = ("smoke", "e2e", "integration")


@pytest.fixture(scope="session")
def client():
    session = Client()
    yield session
    session.close()


@pytest.fixture(scope="module")
def test_user():
    yield functional.create_user()


@pytest.fixture(scope="session")
def get_endpoint_link():
    def _get_endpoint_link(version: Literal["live"] | Literal["demo"] | Literal["v2"], path: str):
        if version == "live":
            return constants.LIVE_API_LINK.join(path)
        elif version == "demo":
            return constants.DEMO_API_LINK.join(path)
        elif version == "v2":
            return constants.V2_API_LINK.join(path)

    return _get_endpoint_link


@pytest.fixture(scope="module")
def registered_user(client: Client, test_user: UserInfo, get_endpoint_link: EndpointCreator) -> UserInfo:
    assert registration_flow(client, test_user, get_endpoint_link), "Registration failed"

    return test_user


@pytest.fixture(scope="session")
def borders_env(client: Client, get_endpoint_link: EndpointCreator) -> UserInfo:
    """Registered user for the country requests, skips when the Polish border is not synced."""
    user = functional.create_user()
    assert registration_flow(client, user, get_endpoint_link), "Registration failed"

    r = country_at_point(client, user, get_endpoint_link, constants.COUNTRY_PL_POINT)
    if r.status_code == 404:
        pytest.skip("Country tests need the Polish border, run POST /geo-zone/border/sync?country_tag=PL")

    return user


@pytest.fixture(scope="session")
def checkin_env(client: Client, get_endpoint_link: EndpointCreator, borders_env: UserInfo) -> None:
    # Privileges and drones are given only through the demo API
    if not Config.is_server_in_debug:
        pytest.skip("Check-in tests need the demo API, run the server with DEBUG")

    # the jurisdiction check needs the Polish border (borders_env) and its geo-zone catalog
    lon, lat = constants.CHECKIN_CONSENT_POINT
    r = client.get(
        get_endpoint_link("live", "geo-zone/"),
        params={
            "country_tag": "PL",
            "min_lon": lon - 0.01, "min_lat": lat - 0.01, "max_lon": lon + 0.01, "max_lat": lat + 0.01,
        },
    )
    if r.status_code != 200:
        pytest.skip("Check-in tests need the geo-zone catalog, run POST /geo-zone/sync")


@pytest.fixture(scope="module")
def pilot(client: Client, get_endpoint_link: EndpointCreator, checkin_env: None) -> Iterator[PilotInfo]:
    yield from pilot_lifetime(client, get_endpoint_link)


@pytest.fixture(scope="module")
def drone_owner(client: Client, get_endpoint_link: EndpointCreator) -> UserInfo:
    """Registered pilot whose drone park the tests fill."""
    user = functional.create_user()
    assert registration_flow(client, user, get_endpoint_link), "Registration failed"

    return user


@pytest.fixture(scope="module")
def drone_catalog(client: Client, get_endpoint_link: EndpointCreator, drone_owner: UserInfo) -> dict[str, dict]:
    """Catalog drone models by "manufacturer model_name", seeded through the demo API."""
    if not Config.is_server_in_debug:
        pytest.skip("Drone park tests need the demo API, run the server with DEBUG")

    assert seed_models(client, get_endpoint_link).status_code == 200, "Seeding the drone models failed"

    r = drone_models(client, drone_owner, get_endpoint_link)
    return {f"{model['manufacturer']} {model['model_name']}": model for model in r.json()}


@pytest.fixture(scope="session")
def moderator_token(get_endpoint_link: EndpointCreator) -> Optional[str]:
    """Access token of the seeded test moderator, None when TEST_MODERATOR_EMAIL/PASSWORD are not set."""
    if not constants.MODERATOR_EMAIL or not constants.MODERATOR_PASSWORD:
        return None

    # Own client: the shared one would keep the refresh cookie and send it in the moderator auth tests
    with Client() as session:
        r = moderator_login(session, constants.MODERATOR_EMAIL, constants.MODERATOR_PASSWORD, get_endpoint_link)
    assert r.status_code == 200, f"Test moderator login failed: {r.text}"

    return r.json()["access_token"]


@pytest.fixture(scope="session")
def moderator(moderator_token: Optional[str]) -> str:
    if moderator_token is None:
        pytest.skip("Moderation tests need a seeded moderator, set TEST_MODERATOR_EMAIL and TEST_MODERATOR_PASSWORD")

    return moderator_token


@pytest.fixture(scope="session")
def other_moderator(get_endpoint_link: EndpointCreator) -> str:
    """Access token of a second seeded moderator, for a request someone else reviews."""
    if not constants.OTHER_MODERATOR_EMAIL or not constants.OTHER_MODERATOR_PASSWORD:
        pytest.skip("Set TEST_OTHER_MODERATOR_EMAIL and TEST_OTHER_MODERATOR_PASSWORD of a second seeded moderator")

    with Client() as session:
        r = moderator_login(session, constants.OTHER_MODERATOR_EMAIL, constants.OTHER_MODERATOR_PASSWORD, get_endpoint_link)
    assert r.status_code == 200, f"Second test moderator login failed: {r.text}"

    return r.json()["access_token"]


def check_backend() -> None:
    try:
        r = get(constants.LIVE_API_LINK.join("health"))
        Config.is_server_ready = (r.status_code == 200)

        r = get(constants.DEMO_API_LINK)
        Config.is_server_in_debug = (r.status_code == 200)
    except (RequestError, ConnectError):
        return


def _suite_of(item: pytest.Item) -> str:
    return item.path.relative_to(TESTS_ROOT).parts[0]


def _module_of(item: pytest.Item) -> Optional[str]:
    # tests/<suite>/<module>/test_*.py
    parts = item.path.relative_to(TESTS_ROOT).parts

    return parts[1] if len(parts) > 2 else None


def _module_option(config: pytest.Config, name: str, env: str) -> set[str]:
    values = config.getoption(name) or [os.getenv(env, "")]

    return {module.strip() for value in values for module in value.split(",") if module.strip()}


def pytest_addoption(parser: pytest.Parser):
    parser.addoption(
        "--suite",
        choices=SUITES,
        default=os.getenv("TEST_SUITE", "smoke"),
        help="Test suite to run after smoke tests (env: TEST_SUITE, default: smoke)",
    )
    parser.addoption(
        "--module",
        action="append",
        help="Run only these modules, comma separated, repeatable (env: TEST_MODULES)",
    )
    parser.addoption(
        "--exclude-module",
        action="append",
        help="Skip these modules, comma separated, repeatable (env: TEST_EXCLUDE_MODULES)",
    )


def pytest_sessionstart(session: pytest.Session):
    # Smoke tests don't talk to the server
    if session.config.getoption("suite") == "smoke":
        return

    check_backend()

    if not Config.is_server_ready:
        pytest.exit("Server is down or in critical condition", 1)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]):
    allowed = {"smoke", config.getoption("suite")}
    included = _module_option(config, "module", "TEST_MODULES")
    excluded = _module_option(config, "exclude_module", "TEST_EXCLUDE_MODULES")

    known = {module for item in items if (module := _module_of(item))}
    unknown = (included | excluded) - known
    if unknown:
        raise pytest.UsageError(
            f"Unknown test modules: {', '.join(sorted(unknown))}. Known: {', '.join(sorted(known))}"
        )

    def is_selected(item: pytest.Item) -> bool:
        suite = _suite_of(item)
        if suite == "smoke":
            return True
        if suite not in allowed:
            return False

        module = _module_of(item)
        if included and module not in included:
            return False

        return module not in excluded

    selected = [item for item in items if is_selected(item)]
    deselected = [item for item in items if not is_selected(item)]

    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    report = yield

    if report.failed and _suite_of(item) == "smoke":
        item.session.shouldstop = "Smoke test failed, remaining suites are skipped"

    return report