import pytest
from app.config import Settings


def test_default_secret_allowed_in_local_development(monkeypatch):
    monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    assert Settings(environment="development")


def test_default_secret_refused_on_railway(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings()


def test_short_secret_refused_in_production(monkeypatch):
    monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production", jwt_secret="too-short")
    assert Settings(environment="production", jwt_secret="x" * 40)
