import os
import subprocess
import sys
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parents[2] / "api"
os.environ.setdefault("DATABASE_URL", "postgresql://emt:emt@localhost:5432/emt_test")
os.environ["ADMIN_EMAIL"] = "admin@example.com"
os.environ["ADMIN_PASSWORD"] = "Admin-pass-123"
os.environ["SEED_DEMO"] = "true"
os.environ["ENFORCE_2FA"] = "false"  # tested on its own in test_security.py
os.environ["LOGIN_RATE_PER_MINUTE"] = "1000"
os.environ.pop("REDIS_URL", None)
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret"
sys.path.insert(0, str(API_DIR))


def _reset_db():
    from app.config import get_settings
    from sqlalchemy import create_engine, text

    eng = create_engine(get_settings().sqlalchemy_url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=API_DIR, check=True, env=os.environ)
    subprocess.run([sys.executable, "-m", "app.seed"], cwd=API_DIR, check=True, env=os.environ)


@pytest.fixture(scope="session")
def client():
    _reset_db()
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        yield c


def login(client, email="admin@example.com", password="Admin-pass-123"):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin(client):
    return login(client)
