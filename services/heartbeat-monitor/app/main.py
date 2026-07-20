"""heartbeat-monitor: the independent dead-man's-switch for the alerting pipeline.

Alertmanager routes the always-firing `Watchdog` alert here as a webhook, so this
service receives a POST /heartbeat every ~30s FOR AS LONG AS the whole chain
(vmalert -> Alertmanager -> routing) is healthy. This process is deliberately
independent of vmalert and Alertmanager: if EITHER of them (or the routing) dies,
the heartbeats stop, and after DEAD_THRESHOLD seconds this switch TRIPS —
regardless of whether any component managed to emit an alert about its own death.

On trip it (1) logs a loud structured `DEAD_MANS_SWITCH_TRIPPED` line and (2) sends
a distinct email straight to Mailpit over SMTP. It exposes Prometheus gauges so the
same signal is visible in VictoriaMetrics / Grafana. Recovery (heartbeats resume)
logs a recovery line and flips the tripped gauge back to 0.
"""

import os
import smtplib
import threading
import time
from contextlib import asynccontextmanager
from email.message import EmailMessage

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest

from app.obs import log_json

# Seconds without a heartbeat before the switch trips.
DEAD_THRESHOLD = float(os.getenv("DEAD_THRESHOLD", "90"))
# host:port of the Mailpit SMTP catcher for the trip email.
MAILPIT_SMTP = os.getenv("MAILPIT_SMTP", "mailpit.observability.svc:1025")
# How often the background loop evaluates liveness.
CHECK_INTERVAL = float(os.getenv("CHECK_INTERVAL", "10"))

EMAIL_FROM = os.getenv("DMS_EMAIL_FROM", "deadmanswitch@minioracle.local")
EMAIL_TO = os.getenv("DMS_EMAIL_TO", "oncall@minioracle.local")
EMAIL_SUBJECT = os.getenv(
    "DMS_EMAIL_SUBJECT",
    "🚨 DEAD MAN'S SWITCH — observability alerting pipeline is DOWN",
)

# --- Metrics (also visible in VM / Grafana) ----------------------------------
SECONDS_SINCE_HEARTBEAT = Gauge(
    "deadmanswitch_seconds_since_heartbeat",
    "Seconds since the last Watchdog heartbeat was received from Alertmanager",
)
TRIPPED = Gauge(
    "deadmanswitch_tripped",
    "1 if the dead-man's-switch has tripped (no heartbeat past threshold), else 0",
)
TRIPPED.set(0)

# Shared state guarded by a lock (the POST handler and the monitor thread both touch it).
_lock = threading.Lock()
# Start "alive" so the switch doesn't trip before the first heartbeat arrives.
_last_seen = time.monotonic()
_tripped = False


def _send_trip_email(seconds_since: float) -> None:
    """Best-effort SMTP send to Mailpit announcing the trip."""
    host, _, port = MAILPIT_SMTP.partition(":")
    port = int(port or "1025")
    msg = EmailMessage()
    msg["From"] = EMAIL_FROM
    msg["To"] = EMAIL_TO
    msg["Subject"] = EMAIL_SUBJECT
    msg.set_content(
        "The observability alerting pipeline dead-man's-switch has TRIPPED.\n\n"
        f"No Watchdog heartbeat has been received for {seconds_since:.0f}s "
        f"(threshold {DEAD_THRESHOLD:.0f}s).\n\n"
        "This means vmalert -> Alertmanager -> routing is NOT delivering the "
        "always-firing Watchdog alert. The alerting pipeline itself may be down; "
        "alerts about real incidents may NOT be reaching on-call.\n"
    )
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        smtp.send_message(msg)


def _monitor_loop() -> None:
    """Every CHECK_INTERVAL: update the gauge, trip on silence, recover on resume."""
    global _tripped
    while True:
        time.sleep(CHECK_INTERVAL)
        with _lock:
            seconds_since = time.monotonic() - _last_seen
            SECONDS_SINCE_HEARTBEAT.set(seconds_since)

            if seconds_since > DEAD_THRESHOLD and not _tripped:
                _tripped = True
                TRIPPED.set(1)
                log_json(
                    event="DEAD_MANS_SWITCH_TRIPPED",
                    level="critical",
                    seconds_since_heartbeat=round(seconds_since, 1),
                    threshold=DEAD_THRESHOLD,
                    message="No Watchdog heartbeat past threshold — alerting pipeline is DOWN",
                )
                try:
                    _send_trip_email(seconds_since)
                    log_json(event="dms_email_sent", to=EMAIL_TO, smarthost=MAILPIT_SMTP)
                except Exception as exc:  # SMTP down / DNS — log, don't crash the loop
                    log_json(
                        event="dms_email_failed",
                        level="error",
                        error=type(exc).__name__,
                        detail=str(exc),
                    )
            elif seconds_since <= DEAD_THRESHOLD and _tripped:
                _tripped = False
                TRIPPED.set(0)
                log_json(
                    event="dead_mans_switch_recovered",
                    level="info",
                    seconds_since_heartbeat=round(seconds_since, 1),
                    message="Watchdog heartbeats resumed — alerting pipeline recovered",
                )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Seed liveness and start the background dead-man's-switch monitor thread."""
    global _last_seen
    with _lock:
        _last_seen = time.monotonic()
    threading.Thread(target=_monitor_loop, name="dms-monitor", daemon=True).start()
    log_json(
        event="heartbeat_monitor_started",
        dead_threshold=DEAD_THRESHOLD,
        check_interval=CHECK_INTERVAL,
        mailpit_smtp=MAILPIT_SMTP,
    )
    yield


app = FastAPI(title="heartbeat-monitor", lifespan=lifespan)


@app.post("/heartbeat")
async def heartbeat():
    """Alertmanager's Watchdog webhook target — records liveness of the pipeline."""
    global _last_seen
    with _lock:
        _last_seen = time.monotonic()
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    return {"status": "ok"}
