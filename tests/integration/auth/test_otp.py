from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from httpx import Client

from tests import constants
from tests.config import Config
from tests.types import EndpointCreator, UserInfo
from tests.utils import functional
from tests.utils.behavioural.registration_behaviour import (
    registration_end, registration_request_otp, registration_verify_otp
)


RACE_REQUESTS = 5


@pytest.fixture(autouse=True)
def _debug_only():
    # The right code is known only in DEBUG, and the rate limits there do not cut the attempts short
    if not Config.is_server_in_debug:
        pytest.skip("OTP tests need the fixed OTP_CODE, run the server with DEBUG")


def _request_code(client: Client, user: UserInfo, get_endpoint_link: EndpointCreator) -> None:
    r = registration_request_otp(client, user, get_endpoint_link)
    assert r.status_code == 200, f"request-otp failed: {r.text}"
    user["tokens"]["verify_token"] = r.json()["token"]


def _wrong_attempts(client: Client, user: UserInfo, get_endpoint_link: EndpointCreator, count: int) -> None:
    for attempt in range(1, count + 1):
        r = registration_verify_otp(client, user, get_endpoint_link, code=functional.wrong_otp_code())
        assert r.status_code == 400, f"Wrong code #{attempt} should be rejected: {r.text}"


def _all_at_once(count: int, send) -> list[int]:
    """Runs send(client) in count threads, released together, and returns the sorted status codes."""
    barrier = Barrier(count)

    def run(_: int) -> int:
        # a client per thread, the requests must really run at the same time
        with Client() as client:
            barrier.wait()
            return send(client).status_code

    with ThreadPoolExecutor(max_workers=count) as pool:
        return sorted(pool.map(run, range(count)))


def test_right_code_passes_on_last_attempt(client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator):
    _request_code(client, new_user, get_endpoint_link)
    _wrong_attempts(client, new_user, get_endpoint_link, constants.OTP_ATTEMPTS - 1)

    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 200, f"Right code within {constants.OTP_ATTEMPTS} attempts should pass: {r.text}"


def test_right_code_rejected_after_attempts_run_out(
    client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator
):
    _request_code(client, new_user, get_endpoint_link)
    _wrong_attempts(client, new_user, get_endpoint_link, constants.OTP_ATTEMPTS)

    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 400, f"Code must be burned after {constants.OTP_ATTEMPTS} wrong attempts: {r.text}"


def test_new_code_resets_attempts(client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator):
    _request_code(client, new_user, get_endpoint_link)
    _wrong_attempts(client, new_user, get_endpoint_link, constants.OTP_ATTEMPTS)

    _request_code(client, new_user, get_endpoint_link)
    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 200, f"A new code must start with a fresh attempt counter: {r.text}"


def test_code_is_single_use(client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator):
    _request_code(client, new_user, get_endpoint_link)

    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 200, f"verify-otp failed: {r.text}"

    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 400, f"A used code must not pass again: {r.text}"


def test_concurrent_verify_passes_once(client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator):
    _request_code(client, new_user, get_endpoint_link)

    codes = _all_at_once(RACE_REQUESTS, lambda c: registration_verify_otp(c, new_user, get_endpoint_link))

    assert codes == [200] + [400] * (RACE_REQUESTS - 1), f"Only one of the concurrent verify-otp may pass: {codes}"


def test_concurrent_register_creates_one_account(
    client: Client, new_user: UserInfo, get_endpoint_link: EndpointCreator
):
    _request_code(client, new_user, get_endpoint_link)
    r = registration_verify_otp(client, new_user, get_endpoint_link)
    assert r.status_code == 200, f"verify-otp failed: {r.text}"
    new_user["tokens"]["register_token"] = r.json()["token"]

    codes = _all_at_once(RACE_REQUESTS, lambda c: registration_end(c, new_user, get_endpoint_link))

    assert codes == [200] + [409] * (RACE_REQUESTS - 1), f"Only one of the concurrent registrations may pass: {codes}"
