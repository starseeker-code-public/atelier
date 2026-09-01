from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database — two roles (see docs/multi-tenancy.md):
    # app role is subject to RLS; admin role owns tables (migrations, platform ops).
    database_url: str = "postgresql+asyncpg://atelier_app:atelier_app@localhost:5436/atelier"
    database_admin_url: str = "postgresql+asyncpg://atelier:atelier@localhost:5436/atelier"

    # Redis
    redis_url: str = "redis://localhost:6383/0"  # dev compose maps 6383 (6379 + 4)

    # RabbitMQ
    rabbitmq_url: str = "amqp://atelier:atelier@localhost:5676//"  # dev compose maps 5676 (5672 + 4)
    celery_result_backend: str = "redis://localhost:6383/1"
    pending_order_ttl_hours: int = 24  # carts older than this are expired by cron
    paying_order_ttl_hours: int = 24  # abandoned paying orders: PI cancel + restock

    # Auth
    secret_key: str = "change-me-in-production"
    access_token_ttl_seconds: int = 900  # 15 min
    refresh_token_ttl_seconds: int = 2_592_000  # 30 days
    customer_session_ttl_seconds: int = 1_209_600  # 14 days, sliding
    email_verify_ttl_seconds: int = 86_400  # 24 h
    password_reset_ttl_seconds: int = 1_800  # 30 min

    # Stripe
    stripe_secret_key: str = ""  # sk_test_... must be set in .env
    stripe_publishable_key: str = ""  # pk_test_... safe to expose to browsers
    # Deterministic in-process fakes instead of Stripe API calls — local dev
    # and e2e only (like the console email backend). Refused in production.
    stripe_fake: bool = False
    stripe_webhook_signing_secret: str = ""  # whsec_...
    stripe_application_fee_pct: float = 0.05  # 5%

    # Anthropic
    anthropic_api_key: str = ""
    ai_enabled: bool = True
    ai_model: str = "claude-haiku-4-5-20251001"
    # Haiku 4.5 pricing in micro-USD per token: $1/MTok in, $5/MTok out
    ai_input_cost_micros_per_token: int = 1
    ai_output_cost_micros_per_token: int = 5

    # Email
    email_backend: str = "console"  # console | postmark (postmark lands in Phase 9)
    postmark_server_token: str = ""
    postmark_from_email: str = "hello@atelier.example"

    # Rate limits (brief §8.3) — configurable so tests can tighten them
    login_rate_capacity: int = 5
    login_rate_period_seconds: int = 900  # 5 attempts / 15 min per (ip, email)
    signup_rate_capacity: int = 10
    signup_rate_period_seconds: int = 3600  # 10 / hour per ip
    token_rate_capacity: int = 30
    token_rate_period_seconds: int = 3600  # verify + reset-confirm attempts per ip

    # Platform
    base_domain: str = "atelier.localhost"
    environment: str = "development"  # development | production


settings = Settings()
