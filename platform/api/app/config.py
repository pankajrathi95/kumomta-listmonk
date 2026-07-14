from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Kumo Agency"
    app_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8080"
    secret_key: str = "change-me-in-production-use-long-random-string"
    access_token_expire_minutes: int = 60 * 24 * 7
    database_url: str = "postgresql+psycopg2://saas:saas@db:5432/kumo_saas"
    redis_url: str = "redis://redis:6379/0"

    # Sending backend
    kumo_inject_url: str = "http://kumod:8000/api/inject/v1"
    kumo_log_dir: str = "/var/log/kumomta"
    public_ip: str = ""
    helo_hostname: str = "mail.localhost"
    policy_dir: str = "/data/policy"
    default_envelope_local: str = "bounce"
    dkim_selector: str = "kumo1"

    # Listmonk deep link
    listmonk_public_url: str = "http://localhost/admin"

    # Stripe (optional — billing works in "manual" mode without keys)
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_starter: str = ""
    stripe_price_growth: str = ""
    stripe_price_pro: str = ""

    # Platform
    bootstrap_admin_email: str = "admin@example.com"
    bootstrap_admin_password: str = "ChangeMeNow!123"
    bootstrap_org_name: str = "Demo Agency"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
