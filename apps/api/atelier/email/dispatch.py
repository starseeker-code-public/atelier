"""Where transactional email is triggered from request handlers.

- console backend (dev/tests): build + record inline, same builders as prod
- postmark backend (prod): enqueue the Celery task by id; the worker
  re-fetches fresh data and talks to Postmark with retries

Enqueueing after the caller's DB work means a task can theoretically fire for
a transaction that later rolls back — callers invoke dispatch_* as their last
step inside `idempotent_operation`/webhook handlers where the commit follows
immediately; the worker re-fetching by id also no-ops if the row is missing.
"""

from ..models import Order, ShippingLabel, User
from ..settings import settings
from . import messages, tasks
from .backend import ConsoleEmailBackend


def _console() -> bool:
    return settings.email_backend != "postmark"


async def dispatch_welcome(user: User, shop_name: str) -> None:
    if _console():
        await ConsoleEmailBackend().send(messages.welcome(user, shop_name))
    else:
        tasks.send_welcome.delay(str(user.id))


async def dispatch_order_confirmation(order: Order, user: User) -> None:
    if _console():
        await ConsoleEmailBackend().send(messages.order_confirmation(order, user))
    else:
        tasks.send_order_confirmation.delay(str(order.id))


async def dispatch_shipping_update(order: Order, user: User, label: ShippingLabel) -> None:
    if _console():
        await ConsoleEmailBackend().send(messages.shipping_update(order, user, label))
    else:
        tasks.send_shipping_update.delay(str(order.id), str(label.id))


async def dispatch_refund_notice(order: Order, user: User, amount_minor: int) -> None:
    if _console():
        await ConsoleEmailBackend().send(messages.refund_notice(order, user, amount_minor))
    else:
        tasks.send_refund.delay(str(order.id), amount_minor)
