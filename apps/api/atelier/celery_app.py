"""Celery wiring (brief §14): RabbitMQ broker, Redis result backend,
acks-late so a worker crash requeues instead of losing the task."""

from celery import Celery
from celery.schedules import crontab
from celery.signals import setup_logging as celery_setup_logging

from .logging import setup_logging
from .settings import settings


@celery_setup_logging.connect
def _configure_worker_logging(**kwargs: object) -> None:
    setup_logging()  # structlog everywhere; blocks celery's own config


celery_app = Celery(
    "atelier",
    broker=settings.rabbitmq_url,
    backend=settings.celery_result_backend,
    include=["atelier.email.tasks", "atelier.cron.tasks", "atelier.stripe.tasks"],
)

celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="default",
    task_routes={
        "atelier.email.*": {"queue": "email"},
        "atelier.ai.*": {"queue": "ai"},
        "atelier.stripe.*": {"queue": "stripe"},
    },
    beat_schedule={
        "expire-pending-orders": {
            "task": "atelier.cron.expire_pending_orders",
            "schedule": crontab(minute="*/15"),
        },
        "reconcile-inventory": {
            "task": "atelier.cron.reconcile_inventory",
            "schedule": crontab(hour="4", minute="30"),
        },
    },
    timezone="UTC",
)
