from datetime import date
from email.message import EmailMessage
from functools import cache
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from backend_src.cache.constants import OTP_TTL_SECONDS
from backend_src.models import FlyingPrivileges
from .i18n import DEFAULT_LOCALE, SUPPORTED_LOCALES, translations


TEMPLATES_DIR = Path(__file__).parent / "templates"


@cache
def _environment(locale: str) -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        # .html escapes everything it gets, .txt stays plain
        autoescape=select_autoescape(["html"]),
        extensions=["jinja2.ext.i18n"],
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.policies["ext.i18n.trimmed"] = True
    env.install_gettext_translations(translations(locale), newstyle=True) # type: ignore[attr-defined]
    return env


class EmailFactory:
    """Builds ready to send emails in one locale, an unsupported locale falls back to English."""

    def __init__(self, locale: str = DEFAULT_LOCALE) -> None:
        self.locale = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
        self._env = _environment(self.locale)
        self._ = translations(self.locale).gettext

    def registration_code(self, to: str, code: str) -> EmailMessage:
        # the code leads the subject, Gmail and iOS look there for one-time codes
        subject = self._("%(code)s is your SkyDocker verification code") % {"code": code}
        return self._build(to, subject, "registration_code", code=code, minutes=OTP_TTL_SECONDS // 60)

    def password_reset_code(self, to: str, code: str) -> EmailMessage:
        subject = self._("%(code)s is your SkyDocker password reset code") % {"code": code}
        return self._build(to, subject, "password_reset_code", code=code, minutes=OTP_TTL_SECONDS // 60)

    def verification_received(self, to: str, first_name: str) -> EmailMessage:
        subject = self._("We received your verification request")
        return self._build(to, subject, "verification_received", first_name=first_name)

    def verification_approved(self, to: str, first_name: str, privileges: dict[FlyingPrivileges, date]) -> EmailMessage:
        subject = self._("Your verification request is approved")
        rows = [(privilege.value.upper(), expires.isoformat()) for privilege, expires in sorted(privileges.items())]
        return self._build(to, subject, "verification_approved", first_name=first_name, privileges=rows)

    def verification_rejected(self, to: str, first_name: str, reason: str) -> EmailMessage:
        subject = self._("Your verification request is rejected")
        return self._build(to, subject, "verification_rejected", first_name=first_name, reason=reason)

    def _build(self, to: str, subject: str, template: str, **context: Any) -> EmailMessage:
        context["locale"] = self.locale

        message = EmailMessage()
        message["To"] = to
        message["Subject"] = subject
        message.set_content(self._env.get_template(f"{template}.txt").render(context))
        message.add_alternative(self._env.get_template(f"{template}.html").render(context), subtype="html")
        # after the body, set_content drops every Content-* header
        message["Content-Language"] = self.locale

        return message
