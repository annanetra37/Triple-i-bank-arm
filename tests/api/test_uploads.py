"""US-5.4 virus scan, US-0.3 storage, US-5.5 team notified of bank uploads."""

import socket
import struct
import threading

from app import mailer
from app.config import get_settings

from .test_flow import demo_engagement

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def fake_clamd():
    """A tiny clamd: answers INSTREAM with FOUND for the EICAR test string, OK otherwise."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)

    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                buf = b""
                while not buf.endswith(b"zINSTREAM\0"):
                    buf += conn.recv(1)
                data = b""
                while True:
                    n = struct.unpack("!L", conn.recv(4, socket.MSG_WAITALL))[0]
                    if n == 0:
                        break
                    data += conn.recv(n, socket.MSG_WAITALL)
                conn.sendall(b"stream: Eicar-Test-Signature FOUND\0" if b"EICAR" in data else b"stream: OK\0")

    threading.Thread(target=serve, daemon=True).start()
    return srv


def _doc(client, admin):
    eng = demo_engagement(client, admin)
    docs = client.get(f"/engagements/{eng['id']}/documents", headers=admin).json()
    return eng, docs[-1]


def test_virus_scan_blocks_infected_files(client, admin):
    srv = fake_clamd()
    s = get_settings()
    s.clamav_host, s.clamav_port = "127.0.0.1", srv.getsockname()[1]
    try:
        _, d = _doc(client, admin)
        ok = client.post(f"/documents/{d['id']}/upload", files={"file": ("ok.txt", b"hello")}, headers=admin).json()
        bad = client.post(f"/documents/{d['id']}/upload", files={"file": ("bad.txt", EICAR)}, headers=admin).json()
        assert ok["scan_status"] == "clean" and bad["scan_status"] == "infected"
        assert "Eicar" in bad["scan_detail"]
        assert client.get(f"/document-versions/{ok['id']}/download", headers=admin).status_code == 200
        r = client.get(f"/document-versions/{bad['id']}/download", headers=admin)
        assert r.status_code == 423 and "virus" in r.json()["detail"]
        # scanner down: file is held back until a rescan succeeds
        s.clamav_port = 1
        held = client.post(f"/documents/{d['id']}/upload", files={"file": ("later.txt", b"x")}, headers=admin).json()
        assert held["scan_status"] == "scan_failed"
        assert client.get(f"/document-versions/{held['id']}/download", headers=admin).status_code == 423
        s.clamav_port = srv.getsockname()[1]
        assert client.post(f"/document-versions/{held['id']}/rescan", headers=admin).json()["scan_status"] == "clean"
        assert client.get(f"/document-versions/{held['id']}/download", headers=admin).status_code == 200
        audit = client.get("/audit?action=virus_found", headers=admin).json()
        assert any(e["action"] == "virus_found" for e in audit)
    finally:
        s.clamav_host = None
        srv.close()


def test_without_scanner_files_are_marked_not_scanned(client, admin):
    _, d = _doc(client, admin)
    v = client.post(f"/documents/{d['id']}/upload", files={"file": ("n.txt", b"n")}, headers=admin).json()
    assert v["scan_status"] == "not_scanned"
    info = client.get("/storage/info", headers=admin).json()
    assert info == {"direct_upload": False, "virus_scan": False, "max_mb": 50}
    assert client.post(f"/documents/{d['id']}/upload-url", json={"filename": "a", "size": 1}, headers=admin).status_code == 409


def test_bank_upload_emails_the_team(client, admin, monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject)) or True)
    eng, d = _doc(client, admin)
    client.post("/admin/users", json={"email": "bankup@example.com", "name": "Bank Up", "password": "Bank-pass-123",
                                      "role": "bank_coordinator", "tenant_id": eng["tenant_id"]}, headers=admin)
    from .conftest import login
    h = login(client, "bankup@example.com", "Bank-pass-123")
    r = client.post(f"/documents/{d['id']}/upload", files={"file": ("bank.pdf", b"%PDF")}, headers=h)
    assert r.status_code == 200, r.text
    assert sent and "uploaded" in sent[0][1] and eng["code"] in sent[0][1]
