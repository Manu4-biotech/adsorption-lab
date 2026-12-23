"""Environment-based configuration. No secret has a usable default in production."""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "development"  # development | test | production
    database_url: str = "postgresql+psycopg://adslab:adslab@localhost:5432/adslab"
    secret_key: str = ""
    access_token_hours: int = 12
    storage: str = "disk"  # disk | database (for hosts that erase local files)
    storage_dir: str = "./storage"
    max_upload_mb: int = 25
    cors_origins: str = "http://localhost:3000"
    login_attempts_per_minute: int = 10
    signup_code: str = ""  # when set, registering needs this code
    # AI assistant: optional. Without a key the assistant only quotes stored passages.
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-6"

    def check(self) -> None:
        if len(self.secret_key) < 32:
            raise RuntimeError(
                "SECRET_KEY must be set to at least 32 characters "
                '(python -c "import secrets; print(secrets.token_urlsafe(48))").'
            )


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.check()
    return s
