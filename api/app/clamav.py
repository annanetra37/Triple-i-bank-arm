"""Virus scan with ClamAV (US-5.4), over the clamd INSTREAM protocol (no extra library).

Set CLAMAV_HOST (and CLAMAV_PORT, default 3310) to a clamd service, e.g. a Railway service built from
the official `clamav/clamav` image on the private network (`clamav.railway.internal`).
Without CLAMAV_HOST files are stored as "not scanned".
"""

from __future__ import annotations

import socket
import struct

from .config import get_settings

CHUNK = 64 * 1024


def enabled() -> bool:
    return bool(get_settings().clamav_host)


def scan(data: bytes) -> tuple[str, str | None]:
    """Return (status, detail): status is clean, infected, scan_failed or not_scanned."""
    s = get_settings()
    if not s.clamav_host:
        return "not_scanned", None
    try:
        with socket.create_connection((s.clamav_host, s.clamav_port), timeout=60) as sock:
            sock.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), CHUNK):
                part = data[i:i + CHUNK]
                sock.sendall(struct.pack("!L", len(part)) + part)
            sock.sendall(struct.pack("!L", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                got = sock.recv(4096)
                if not got:
                    break
                reply += got
        text = reply.rstrip(b"\0").decode(errors="replace")
        if text.endswith("OK"):
            return "clean", None
        if text.endswith("FOUND"):
            return "infected", text.split(":", 1)[-1].replace("FOUND", "").strip()
        return "scan_failed", text[:200]
    except OSError as e:
        return "scan_failed", f"virus scanner not reachable: {e}"
