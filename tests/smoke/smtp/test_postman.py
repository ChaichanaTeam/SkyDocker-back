import asyncio
from email.message import EmailMessage

import pytest
from fastapi import BackgroundTasks

from backend_src.api.dependencies import get_postman
from backend_src.smtp import MailerError, Postman, postman as postman_module


def _message() -> EmailMessage:
    message = EmailMessage()
    message["To"] = "pilot@sky.test"
    message["Subject"] = "test"
    message.set_content("hi")
    return message


def test_send_runs_in_background():
    background = BackgroundTasks()
    message = _message()

    Postman(background, "en").send(message)

    assert len(background.tasks) == 1, "The email is queued, not sent in the request"
    task = background.tasks[0]
    assert task.func is postman_module.deliver and task.args == (message,)


def test_deliver_sends_through_mailer(monkeypatch: pytest.MonkeyPatch):
    sent: list[EmailMessage] = []

    class Mailer:
        async def send(self, message: EmailMessage) -> None:
            sent.append(message)

    async def get_mailer():
        yield Mailer()

    monkeypatch.setattr(postman_module, "get_mailer", get_mailer)
    message = _message()
    asyncio.run(postman_module.deliver(message))

    assert sent == [message]


@pytest.mark.parametrize("error", [MailerError("down"), RuntimeError("boom")])
def test_deliver_swallows_errors(monkeypatch: pytest.MonkeyPatch, error: Exception):
    async def get_mailer():
        raise error
        yield  # pragma: no cover

    monkeypatch.setattr(postman_module, "get_mailer", get_mailer)

    # the response is out already, a failed email must not raise
    asyncio.run(postman_module.deliver(_message()))


@pytest.mark.parametrize("header", [None, "pl-PL,pl;q=0.9", "en-US"])
def test_postman_dependency_resolves_locale(header: str | None):
    postman = asyncio.run(get_postman(BackgroundTasks(), header))
    assert postman.letters.locale == "en"
