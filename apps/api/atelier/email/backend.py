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


def get_email_backend() -> EmailBackend:
    if settings.email_backend == "console":
        return ConsoleEmailBackend()
    raise NotImplementedError(f"email backend {settings.email_backend!r} arrives in Phase 9")
