from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Comma-separated API keys that may send mail (Bearer token)
    api_keys: str = "re_dev_change_me"

    # Comma-separated domains allowed in From (e.g. example.com,mail.example.com)
    allowed_domains: str = "example.com"

    # KumoMTA HTTP inject endpoint (docker network)
    kumo_inject_url: str = "http://kumod:8000/api/inject/v1"

    # Default envelope sender local-part when not specified
    default_envelope_local: str = "bounce"

    # Service metadata
    service_name: str = "kumo-send"
    public_base_url: str = "http://localhost"

    @property
    def api_key_set(self) -> set[str]:
        return {k.strip() for k in self.api_keys.split(",") if k.strip()}

    @property
    def domain_set(self) -> set[str]:
        return {d.strip().lower() for d in self.allowed_domains.split(",") if d.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
