"""Pure builders for transactional emails — shared by the inline console path
(dev/tests) and the Celery→Postmark path (prod), so both send the same words."""

from ..models import Order, ShippingLabel, User
from .backend import EmailMessage


def welcome(user: User, shop_name: str) -> EmailMessage:
    return EmailMessage(
        to=user.email,
        subject=f"Welcome to {shop_name}",
        body=(f"Your email is verified and your {shop_name} account is ready.\n" "Happy browsing!"),
    )


def order_confirmation(order: Order, user: User) -> EmailMessage:
    lines = "\n".join(
        f"  {item.quantity} x {item.title_snapshot} — "
        f"{item.unit_price_minor * item.quantity / 100:.2f} {order.currency}"
        for item in order.items
    )
    return EmailMessage(
        to=user.email,
        subject="Your order is confirmed",
        body=(
            f"Order {order.id} is confirmed.\n\n{lines}\n\n"
            f"Total: {order.total_minor / 100:.2f} {order.currency}."
        ),
    )


def shipping_update(order: Order, user: User, label: ShippingLabel) -> EmailMessage:
    return EmailMessage(
        to=user.email,
        subject="Your order has shipped",
        body=(
            f"Order {order.id} is on its way.\n"
            f"Carrier: {label.carrier}\nTracking number: {label.tracking_number}"
        ),
    )


def refund_notice(order: Order, user: User, amount_minor: int) -> EmailMessage:
    return EmailMessage(
        to=user.email,
        subject="Your refund is on its way",
        body=(
            f"We refunded {amount_minor / 100:.2f} {order.currency} "
            f"for order {order.id}. It should reach your payment method in 5-10 days."
        ),
    )
