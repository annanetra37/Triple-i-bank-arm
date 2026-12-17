import pytest
from app.config import Settings

DB = "postgresql://u:p@db.internal:5432/railway"


@pytest.fixture
def on_railway(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_local_development_needs_nothing(monkeypatch):
    for v in ("RAILWAY_ENVIRONMENT_NAME", "RAILWAY_PROJECT_ID", "JWT_SECRET", "DATABASE_URL"):
        monkeypatch.delenv(v, raising=False)
    assert Settings(environment="development").deployed is False


def test_railway_without_jwt_secret_is_fine(on_railway):
    s = Settings(database_url=DB)
    assert s.deployed and s.jwt_secret is None  # a secret is generated and stored in the database


def test_railway_without_database_url_explains_the_fix(on_railway):
    with pytest.raises(ValueError, match=r"DATABASE_URL is not set.*Postgres\.DATABASE_URL"):
        Settings()


def test_short_jwt_secret_refused_when_deployed(on_railway):
    with pytest.raises(ValueError, match="JWT_SECRET is too short"):
        Settings(database_url=DB, jwt_secret="too-short")
    assert Settings(database_url=DB, jwt_secret="x" * 40)


def test_railway_with_empty_database_url_explains_the_reference(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.setenv("DATABASE_URL", "")
    with pytest.raises(ValueError, match="names a service that does not exist"):
        Settings(_env_file=None)
