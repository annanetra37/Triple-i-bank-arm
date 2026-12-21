"""Error monitoring (US-0.5). Set SENTRY_DSN to send errors to Sentry; without it nothing is sent.

No personal data leaves the toolkit: request bodies, cookies and user details are not sent
(send_default_pii is off), and the Authorization and X-Reason headers are removed.
"""

from __future__ import annotations

import logging
import os

log = logging.getLogger("emt.monitoring")
_SCRUB = {"authorization", "x-reason", "cookie"}


def _before_send(event, hint):
    req = event.get("request") or {}
    headers = req.get("headers")
    if isinstance(headers, dict):
        req["headers"] = {k: ("[removed]" if k.lower() in _SCRUB else v) for k, v in headers.items()}
    req.pop("data", None)
    req.pop("cookies", None)
    event.pop("user", None)
    return event


def init(component: str) -> bool:
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed")
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("ENVIRONMENT", "development"),
        release=os.environ.get("RAILWAY_GIT_COMMIT_SHA") or None,
        send_default_pii=False,
        traces_sample_rate=float(os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0")),
        before_send=_before_send,
        server_name=component,
    )
    sentry_sdk.set_tag("component", component)
    log.info("Error monitoring is on (Sentry)", extra={"component": component})
    return True
