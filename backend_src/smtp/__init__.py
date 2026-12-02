__all__ = [
    "Mailer",
    "SMTPMailer",
    "DummyMailer",
    "MailerError",
    "get_mailer",
    "SMTP_SETTINGS",
]


from .client import DummyMailer, Mailer, MailerError, SMTPMailer, get_mailer
from .constants import SMTP_SETTINGS
