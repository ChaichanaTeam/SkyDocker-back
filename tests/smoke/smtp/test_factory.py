from datetime import date
from email.message import EmailMessage

import pytest

from backend_src.models import FlyingPrivileges
from backend_src.smtp import EmailFactory, resolve_locale


TO = "pilot@sky.test"
CODE = "K7QX2M"


def _parts(message: EmailMessage) -> tuple[str, str]:
    text = message.get_body(("plain",))
    html = message.get_body(("html",))
    assert text is not None and html is not None, "An email carries both a text and an HTML part"
    return text.get_content(), html.get_content() # type: ignore[union-attr]


ALL_EMAILS = {
    "registration_code": lambda f: f.registration_code(TO, CODE),
    "password_reset_code": lambda f: f.password_reset_code(TO, CODE),
    "verification_received": lambda f: f.verification_received(TO, "Jan"),
    "verification_approved": lambda f: f.verification_approved(TO, "Jan", {FlyingPrivileges.A1: date(2030, 1, 15)}),
    "verification_rejected": lambda f: f.verification_rejected(TO, "Jan", "Blurry photo"),
}


@pytest.mark.parametrize("name", ALL_EMAILS)
def test_email_is_complete(name: str):
    message = ALL_EMAILS[name](EmailFactory())

    assert message["To"] == TO
    assert message["Subject"], f"{name} has no subject"
    assert message.get_content_type() == "multipart/alternative"
    assert [part.get_content_type() for part in message.iter_parts()] == ["text/plain", "text/html"]


@pytest.mark.parametrize("name, phrase", [
    ("registration_code", "Your verification code is"),
    ("password_reset_code", "Your password reset code is"),
])
def test_code_is_detectable(name: str, phrase: str):
    message = ALL_EMAILS[name](EmailFactory())
    text, html = _parts(message)

    assert message["Subject"].startswith(CODE), "Mail clients look for the code at the start of the subject"
    assert f"{phrase} {CODE}" in text
    assert text.count(CODE) == 1 and html.count(CODE) == 1, "The code appears once in each part"
    assert f">{CODE}</span>" in html, "The code stands in its own element"


def test_approved_lists_privileges():
    message = EmailFactory().verification_approved(TO, "Jan", {
        FlyingPrivileges.STS01: date(2028, 5, 1),
        FlyingPrivileges.A1: date(2030, 1, 15),
    })
    text, html = _parts(message)

    assert "Jan" in text and "Jan" in html
    assert text.index("A1") < text.index("STS01"), "Privileges are sorted"
    for part in (text, html):
        assert "2030-01-15" in part and "2028-05-01" in part


def test_rejection_reason_is_escaped_in_html():
    reason = "<b>Blurry</b> photo"
    text, html = _parts(EmailFactory().verification_rejected(TO, "Jan", reason))

    assert reason in text
    assert "&lt;b&gt;Blurry&lt;/b&gt; photo" in html
    assert "<b>Blurry</b>" not in html


def test_first_name_is_escaped_in_html():
    _, html = _parts(EmailFactory().verification_received(TO, "<i>Jan</i>"))
    assert "<i>Jan</i>" not in html


def test_unknown_locale_falls_back_to_english():
    factory = EmailFactory("de")
    message = factory.registration_code(TO, CODE)

    assert factory.locale == "en"
    assert message["Content-Language"] == "en"
    assert message["Subject"] == f"{CODE} is your SkyDocker verification code"


@pytest.mark.parametrize("header, locale", [
    (None, "en"),
    ("", "en"),
    ("*", "en"),
    ("en-US", "en"),
    ("EN_gb", "en"),
    ("pl-PL,pl;q=0.9", "en"),
    ("pl-PL,pl;q=0.9,en;q=0.8", "en"),
    ("en;q=0", "en"),
    ("en;q=abc,,;;", "en"),
])
def test_resolve_locale(header: str | None, locale: str):
    assert resolve_locale(header) == locale
