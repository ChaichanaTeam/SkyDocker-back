__all__ = [
    "Mailer",
    "SMTPMailer",
    "DummyMailer",
    "MailerError",
    "get_mailer",
    "SMTP_SETTINGS",
    "EmailFactory",
    "resolve_locale",
    "SUPPORTED_LOCALES",
    "DEFAULT_LOCALE",
    "Postman",
]


from .client import DummyMailer, Mailer, MailerError, SMTPMailer, get_mailer
from .constants import SMTP_SETTINGS
from .factory import EmailFactory
from .i18n import DEFAULT_LOCALE, SUPPORTED_LOCALES, resolve_locale
from .postman import Postman
