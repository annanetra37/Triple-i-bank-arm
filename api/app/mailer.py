"""Outgoing email (password reset, notifications).

Uses SMTP when SMTP_HOST is set (any provider: Postmark, SendGrid, Mailgun, Microsoft 365, Gmail
Workspace...). Without it, emails are written to the log so nothing fails in development.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from .config import get_settings

log = logging.getLogger("emt.mail")


def email_enabled() -> bool:
    return bool(get_settings().smtp_host)


def app_link(path: str, fallback_base: str | None = None) -> str:
    """Absolute link into the web app: APP_URL, else the address the request came from."""
    base = (get_settings().app_url or fallback_base or "").rstrip("/")
    if base and not base.startswith("http"):
        base = "https://" + base
    return f"{base}{path}" if base else path


def send(to: str | list[str], subject: str, body: str) -> bool:
    """Send a plain-text email. Returns True if handed to the SMTP server."""
    s = get_settings()
    rcpts = [to] if isinstance(to, str) else [t for t in to if t]
    if not rcpts:
        return False
    if not s.smtp_host:
        log.info("email not sent (SMTP_HOST not set): to=%s subject=%s", ",".join(rcpts), subject)
        return False
    msg = EmailMessage()
    msg["From"] = s.smtp_from
    msg["To"] = ", ".join(rcpts)
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            if s.smtp_tls:
                smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
        return True
    except Exception as e:  # never break the request because email failed
        log.error("email failed: to=%s subject=%s error=%s", ",".join(rcpts), subject, e)
        return False
