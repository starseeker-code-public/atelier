"""Email delivery backends.

Phase 3 ships the console backend (dev + tests). Phase 9 replaces direct
sending with Celery tasks that talk to Postmark; the backend interface stays.
"""

import logging
from dataclasses import dataclass
from typing import ClassVar, Protocol

from ..settings import settings

logger = logging.getLogger("atelier.email")


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


class EmailBackend(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class ConsoleEmailBackend:
    """Logs the message and records it in `outbox` so tests can assert on it.

    NOTE: the log line includes the recipient — acceptable for a dev-only
    backend; the production path (Postmark, Phase 9) logs message ids only.
    """

    outbox: ClassVar[list[EmailMessage]] = []

    async def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)
        logger.info(
            "email.console_send subject=%r to_domain=%s",
            message.subject,
            message.to.rsplit("@", 1)[-1],
        )


class CeleryEmailBackend:
    """Enqueues delivery to the email queue (Postmark in the worker). Used for
    content-carrying mail (verification/reset tokens) that cannot be re-built
    from ids; domain emails use the id-carrying tasks in tasks.py instead."""

    async def send(self, message: EmailMessage) -> None:
        from .tasks import send_raw  # local import: avoid celery at module import

        send_raw.delay(message.to, message.subject, message.body)


def get_email_backend() -> EmailBackend:
    if settings.email_backend == "console":
        return ConsoleEmailBackend()
    if settings.email_backend == "postmark":
        return CeleryEmailBackend()
    raise ValueError(f"unknown email backend {settings.email_backend!r}")
