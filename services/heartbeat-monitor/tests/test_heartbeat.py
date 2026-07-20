"""Unit tests for the heartbeat-monitor endpoints and trip/recover logic."""

import time

from fastapi.testclient import TestClient

from app import main


def _client() -> TestClient:
    # Context-manager form runs startup/shutdown; startup seeds _last_seen + thread.
    return TestClient(main.app)


def test_heartbeat_records_last_seen():
    with _client() as c:
        assert c.post("/heartbeat").json() == {"status": "ok"}


def test_health_and_ready():
    with _client() as c:
        assert c.get("/healthz").json() == {"status": "ok"}
        assert c.get("/readyz").json() == {"status": "ok"}


def test_metrics_expose_dms_gauges():
    with _client() as c:
        body = c.get("/metrics").text
    assert "deadmanswitch_seconds_since_heartbeat" in body
    assert "deadmanswitch_tripped" in body


def test_trip_email_builds_and_sends(monkeypatch):
    """_send_trip_email should construct a distinct message and hand it to SMTP."""
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=10):
            sent["host"] = host
            sent["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def send_message(self, msg):
            sent["subject"] = msg["Subject"]
            sent["from"] = msg["From"]
            sent["to"] = msg["To"]

    monkeypatch.setattr(main.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(main, "MAILPIT_SMTP", "mailpit.observability.svc:1025")
    main._send_trip_email(120.0)

    assert sent["host"] == "mailpit.observability.svc"
    assert sent["port"] == 1025
    assert "DEAD MAN'S SWITCH" in sent["subject"]
    assert sent["from"] == main.EMAIL_FROM
    assert sent["to"] == main.EMAIL_TO
