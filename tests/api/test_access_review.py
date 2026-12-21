"""US-1.5 session and access review."""

from .conftest import login
from .test_flow import reason


def test_access_review_and_sign_out_everywhere(client, admin):
    t = client.post("/admin/tenants", json={"code": "ACR", "name": "Access bank"}, headers=admin).json()
    u = client.post("/admin/users", json={"email": "acr@example.com", "name": "A", "password": "Right-pass-123",
                                          "role": "bank_coordinator", "tenant_id": t["id"]}, headers=admin).json()
    h = login(client, "acr@example.com", "Right-pass-123")
    tokens = client.post("/auth/login", json={"email": "acr@example.com", "password": "Right-pass-123"}).json()
    rows = {r["email"]: r for r in client.get("/admin/access-review", headers=admin).json()}
    me = rows["acr@example.com"]
    assert me["active"] and me["last_login"] and me["recent_sessions"] and "bank_coordinator (ACR)" in me["roles"]
    csv = client.get("/admin/access-review.csv", headers=admin)
    assert csv.status_code == 200 and "acr@example.com" in csv.text
    assert client.post(f"/admin/users/{u['id']}/sign-out-everywhere", headers=admin).status_code == 422
    import time

    time.sleep(1.1)  # tokens carry whole seconds
    assert client.post(f"/admin/users/{u['id']}/sign-out-everywhere",
                       headers=admin | reason("Laptop lost")).status_code == 200
    assert client.get("/auth/me", headers=h).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    time.sleep(1.1)
    h2 = login(client, "acr@example.com", "Right-pass-123")
    assert client.get("/auth/me", headers=h2).status_code == 200
    assert client.post(f"/admin/users/{u['id']}/active", json={"active": False},
                       headers=admin | reason("Left the bank")).status_code == 200
    assert client.get("/auth/me", headers=h2).status_code == 401
    assert client.post("/auth/login", json={"email": "acr@example.com", "password": "Right-pass-123"}).status_code == 401
    rows = {r["email"]: r for r in client.get("/admin/access-review", headers=admin).json()}
    assert rows["acr@example.com"]["active"] is False
