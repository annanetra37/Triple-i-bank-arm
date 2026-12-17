import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "change-me-in-railway"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://emt:emt@localhost:5432/emt"
    redis_url: str | None = None
    jwt_secret: str = DEFAULT_JWT_SECRET
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    cors_origins: str = "http://localhost:5173"
    # storage: S3-compatible when S3_BUCKET is set, otherwise local disk (dev only)
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str | None = None
    storage_dir: str = "./storage"
    # bootstrap
    admin_email: str | None = None
    admin_password: str | None = None
    seed_demo: bool = False
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    environment: str = "development"

    @model_validator(mode="after")
    def _secret_is_set_outside_development(self) -> "Settings":
        # Railway sets RAILWAY_ENVIRONMENT_NAME on every deployment, so a forgotten ENVIRONMENT still counts.
        deployed = self.environment != "development" or bool(os.environ.get("RAILWAY_ENVIRONMENT_NAME"))
        if deployed and (self.jwt_secret == DEFAULT_JWT_SECRET or len(self.jwt_secret) < 32):
            raise ValueError("JWT_SECRET must be set to a random string of at least 32 characters")
        return self

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url
        # Railway gives postgresql:// ; use the psycopg 3 driver.
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
