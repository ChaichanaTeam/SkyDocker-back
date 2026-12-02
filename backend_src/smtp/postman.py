from email.message import EmailMessage

from fastapi import BackgroundTasks
from loguru import logger

from .client import MailerError, get_mailer
from .factory import EmailFactory


async def deliver(message: EmailMessage) -> None:
    # runs after the response, a failed email must not surface as a request error
    try:
        async for mailer in get_mailer():
            await mailer.send(message)
    except MailerError:
        # get_mailer and the mailer have logged the cause already
        pass
    except Exception:
        logger.exception(f"Email \"{message['Subject']}\" was not sent")


class Postman:
    """Sends emails in the background, after the response is out."""

    def __init__(self, background: BackgroundTasks, locale: str) -> None:
        self._background = background
        # in the locale of the request
        self.letters = EmailFactory(locale)

    def send(self, message: EmailMessage) -> None:
        self._background.add_task(deliver, message)
