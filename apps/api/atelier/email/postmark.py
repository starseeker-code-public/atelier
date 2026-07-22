"""Postmark delivery (sync — runs inside Celery workers)."""

import logging

import httpx

from ..settings import settings
from .backend import EmailMessage

logger = logging.getLogger("atelier.email")

POSTMARK_API = "https://api.postmarkapp.com/email"


def send_via_postmark_sync(message: EmailMessage) -> str:
    """Send one message; returns the Postmark MessageID. Raises on any failure
    so Celery's retry policy (exponential backoff, max 5) takes over."""
    if not settings.postmark_server_token:
        raise RuntimeError("postmark_not_configured")
    response = httpx.post(
        POSTMARK_API,
        json={
            "From": settings.postmark_from_email,
            "To": message.to,
            "Subject": message.subject,
            "TextBody": message.body,
            "MessageStream": "outbound",
        },
        headers={
            "X-Postmark-Server-Token": settings.postmark_server_token,
            "Accept": "application/json",
        },
        timeout=10.0,
    )
    response.raise_for_status()
    message_id = str(response.json().get("MessageID", ""))
    # PII discipline: log the message id, never the recipient address
    logger.info("email.postmark_sent message_id=%s", message_id)
    return message_id
