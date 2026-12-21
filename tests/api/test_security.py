"""US-1.1 / US-0.6: mandatory two-factor, login rate limit, password reset by email."""

import pyotp
from app import ratelimit
from app.config import get_settings

from .conftest import login


def test_admin_must_set_up_two_factor_before_anything_else(client, admin):
    s = get_settings()
    s.enforce_2fa = True
    try:
        h = login(client)  # password still works
        r = client.get("/engagements", headers=h)
        assert r.status_code == 403 and r.json()["detail"] == "two_factor_setup_required"
        me = client.get("/auth/me", headers=h).json()
        assert me["needs_2fa_setup"] and me["two_factor_required"]
        setup = client.post("/auth/totp/setup", headers=h).json()
        assert setup["qr_svg"].startswith("<svg")
        code = pyotp.TOTP(setup["secret"]).now()
        assert client.post("/auth/totp/enable", headers=h, json={"code": code}).status_code == 200
        assert client.get("/engagements", headers=h).status_code == 200
        # From now on the login needs the code
        r = client.post("/auth/login", json={"email": "admin@example.com", "password": "Admin-pass-123"})
        assert r.status_code == 401 and r.json()["detail"] == "two_factor_required"
        r = client.post("/auth/login", json={"email": "admin@example.com", "password": "Admin-pass-123",
                                             "totp": pyotp.TOTP(setup["secret"]).now()})
        assert r.status_code == 200
    finally:
        s.enforce_2fa = False
        # put the admin back without 2FA for the other tests
        from app.db import SessionLocal
        from app.models import User
        db = SessionLocal()
        u = db.query(User).filter_by(email="admin@example.com").one()
        u.totp_enabled, u.totp_secret = False, None
        db.commit()
        db.close()


def test_login_is_rate_limited_per_ip(client):
    s = get_settings()
    old = s.login_rate_per_minute
    s.login_rate_per_minute = 3
    ratelimit.reset()
    try:
        codes = [client.post("/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code
                 for _ in range(5)]
        assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    finally:
        s.login_rate_per_minute = old
        ratelimit.reset()


def test_password_reset_link_works_once(client, admin):
    from app.db import SessionLocal
    from app.models import User
    from app.routers.auth import make_reset_token

    r = client.post("/auth/forgot-password", json={"email": "unknown@example.com"})
    assert r.status_code == 200  # same answer for unknown emails
    assert client.post("/auth/forgot-password", json={"email": "admin@example.com"}).status_code == 200

    db = SessionLocal()
    token = make_reset_token(db.query(User).filter_by(email="admin@example.com").one())
    db.close()
    r = client.post("/auth/reset-password", json={"token": token, "new_password": "New-pass-4567"})
    assert r.status_code == 200, r.text
    assert client.post("/auth/reset-password", json={"token": token, "new_password": "Other-pass-890"}).status_code == 400
    login(client, password="New-pass-4567")
    # restore
    db = SessionLocal()
    t2 = make_reset_token(db.query(User).filter_by(email="admin@example.com").one())
    db.close()
    assert client.post("/auth/reset-password", json={"token": t2, "new_password": "Admin-pass-123"}).status_code == 200
    audit = client.get("/audit?action=password_reset_requested", headers=login(client)).json()
    assert any(e["action"] == "password_reset_requested" for e in audit)
