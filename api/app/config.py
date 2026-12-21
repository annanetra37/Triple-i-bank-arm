import os
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-only-secret-not-for-deployment"
DEFAULT_DATABASE_URL = "postgresql+psycopg://emt:emt@localhost:5432/emt"


def running_on_railway() -> bool:
    return bool(os.environ.get("RAILWAY_ENVIRONMENT_NAME") or os.environ.get("RAILWAY_PROJECT_ID"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = DEFAULT_DATABASE_URL
    redis_url: str | None = None
    # Optional. When unset on a deployment, a random secret is generated once and kept in the
    # database (table app_secrets), so api and worker share it. See security.jwt_secret().
    jwt_secret: str | None = None
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    cors_origins: str = "http://localhost:5173"
    # storage: S3-compatible when S3_BUCKET is set, otherwise local disk (dev only)
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None
    s3_region: str | None = None
    storage_dir: str = "./storage"
    s3_direct_upload: bool = False
    # bootstrap
    admin_email: str | None = None
    admin_password: str | None = None
    seed_demo: bool = False
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    environment: str = "development"
    # Two-factor sign-in is mandatory for Admin and Lead reviewer (US-1.1). Set ENFORCE_2FA=false only
    # for a local test setup.
    enforce_2fa: bool = True
    # Login attempts allowed per IP address per minute (US-0.6), on top of the per-account lockout.
    login_rate_per_minute: int = 10
    # Email (password reset, notifications). Without SMTP_HOST emails are only logged.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "ESG Materiality Toolkit <no-reply@localhost>"
    smtp_tls: bool = True
    # Public address of the web app, used for links in emails (e.g. https://web-production-xxxx.up.railway.app)
    app_url: str | None = None
    # Virus scan (US-5.4): host of a clamd service (Railway: a ClamAV service on the private network).
    clamav_host: str | None = None
    clamav_port: int = 3310

    @property
    def deployed(self) -> bool:
        return self.environment != "development" or running_on_railway()

    @model_validator(mode="after")
    def _check_deployment_settings(self) -> "Settings":
        if not self.deployed:
            return self
        if not self.database_url.strip():
            raise ValueError(
                "DATABASE_URL is empty. Its reference names a service that does not exist: in Railway "
                "check the exact name of your Postgres service (top of its page) and set "
                "DATABASE_URL = ${{<that name>.DATABASE_URL}} on this service, then click Deploy."
            )
        if self.database_url == DEFAULT_DATABASE_URL:
            raise ValueError(
                "DATABASE_URL is not set. In Railway open this service -> Variables -> New Variable: "
                "DATABASE_URL = ${{Postgres.DATABASE_URL}} (use your Postgres service's name), then click Deploy to apply the change."
            )
        if self.jwt_secret is not None and len(self.jwt_secret.strip()) < 32:
            raise ValueError(
                "JWT_SECRET is too short. Use a random string of at least 32 characters, "
                "or delete the variable and the app will generate and store one itself."
            )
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
