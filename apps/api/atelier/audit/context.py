"""Per-request metadata for audit rows, carried in a ContextVar so services
never need `Request` plumbed through (each ASGI request task has its own
context — no cross-request bleed)."""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestMeta:
    ip: str | None
    user_agent: str | None
    request_id: str


request_meta_var: ContextVar[RequestMeta | None] = ContextVar("request_meta", default=None)
