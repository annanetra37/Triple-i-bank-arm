"""US-0.5: monitoring is off without SENTRY_DSN and never sends secrets or personal data."""

from app import monitoring


def test_monitoring_off_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert monitoring.init("api") is False


def test_scrubs_tokens_reasons_and_bodies():
    ev = {"request": {"headers": {"Authorization": "Bearer x", "X-Reason": "secret why", "Accept": "json"},
                      "data": {"password": "p"}, "cookies": {"a": "b"}}, "user": {"email": "a@b.c"}}
    out = monitoring._before_send(ev, {})
    assert out["request"]["headers"] == {"Authorization": "[removed]", "X-Reason": "[removed]", "Accept": "json"}
    assert "data" not in out["request"] and "cookies" not in out["request"] and "user" not in out
