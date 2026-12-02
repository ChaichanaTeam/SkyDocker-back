from email.message import EmailMessage
from typing import AsyncGenerator, Protocol

from aiosmtplib import SMTP, SMTPAuthenticationError, SMTPException
from loguru import logger

from backend_src.core.config import Settings
from .constants import SMTP_SSL_PORT, SMTP_TIMEOUT_SECONDS


class MailerError(Exception):
    pass


class Mailer(Protocol):
    async def send(self, message: EmailMessage) -> None: ...
    async def noop(self) -> bool: ...


def _client() -> SMTP:
    # 465 is TLS from the first byte, other ports upgrade with STARTTLS
    implicit_tls = Settings.SMTP_PORT == SMTP_SSL_PORT

    return SMTP(
        hostname=Settings.SMTP_HOST,
        port=Settings.SMTP_PORT,
        username=Settings.SMTP_USER,
        password=Settings.SMTP_PASS,
        use_tls=implicit_tls,
        start_tls=not implicit_tls,
        timeout=SMTP_TIMEOUT_SECONDS,
    )


class SMTPMailer:
    def __init__(self, smtp: SMTP) -> None:
        self._smtp = smtp

    async def send(self, message: EmailMessage) -> None:
        if message["From"] is None:
            message["From"] = Settings.SMTP_FROM

        try:
            refused, _ = await self._smtp.send_message(message)
        except SMTPException as e:
            logger.error(f"Failed to send email \"{message['Subject']}\": {e}")
            raise MailerError("Failed to send email") from e

        # the server accepted the message but dropped some of the recipients
        for recipient, response in refused.items():
            logger.warning(f"Recipient {recipient} refused: {response.code} {response.message}")

    async def noop(self) -> bool:
        response = await self._smtp.noop()
        return 200 <= response.code <= 299


class DummyMailer:
    """Debug mode mailer, never touches the SMTP server."""

    async def send(self, message: EmailMessage) -> None:
        logger.info(f"Debug mode, email \"{message['Subject']}\" to {message['To']} is not sent")

    async def noop(self) -> bool:
        return True


async def get_mailer() -> AsyncGenerator[Mailer, None]:
    """Connected and logged in mailer, the connection closes on exit."""
    if Settings.DEBUG:
        yield DummyMailer()
        return

    smtp = _client()

    try:
        await smtp.connect()
    except SMTPAuthenticationError as e:
        logger.error(f"SMTP login failed: {e}")
        raise MailerError("SMTP login failed") from e
    except (SMTPException, OSError) as e:
        logger.error(f"SMTP connection failed: {e}")
        raise MailerError("SMTP connection failed") from e

    try:
        yield SMTPMailer(smtp)
    finally:
        try:
            await smtp.quit()
        except (SMTPException, OSError):
            smtp.close()
