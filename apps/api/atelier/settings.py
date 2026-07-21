from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database — two roles (see docs/multi-tenancy.md):
    # app role is subject to RLS; admin role owns tables (migrations, platform ops).
    database_url: str = "postgresql+asyncpg://atelier_app:atelier_app@localhost:5432/atelier"
    database_admin_url: str = "postgresql+asyncpg://atelier:atelier@localhost:5432/atelier"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # RabbitMQ
    rabbitmq_url: str = "amqp://atelier:atelier@localhost:5673//"  # dev compose maps 5673

    # Auth
    secret_key: str = "change-me-in-production"
    access_token_ttl_seconds: int = 900  # 15 min
    refresh_token_ttl_seconds: int = 2_592_000  # 30 days

    # Stripe
    stripe_secret_key: str = ""  # sk_test_... must be set in .env
    stripe_webhook_signing_secret: str = ""  # whsec_...
    stripe_application_fee_pct: float = 0.05  # 5%

    # Anthropic
    anthropic_api_key: str = ""
    ai_enabled: bool = True

    # Postmark
    postmark_server_token: str = ""
    postmark_from_email: str = "hello@atelier.example"

    # Platform
    base_domain: str = "atelier.localhost"
    environment: str = "development"  # development | production


settings = Settings()
