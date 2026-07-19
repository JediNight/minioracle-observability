"""data-feed-adapter: a simulated external price API with fault injection.

Exposes GET /price (with random faults + latency), plus /healthz, /readyz,
/metrics. Metrics are recorded on EVERY call so that the latency histogram's
_count equals the total number of fetches.
"""

import asyncio
import os
import random

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.obs import log_json
from app.pricing import next_price, should_fault

FAULT_RATE = float(os.getenv("FAULT_RATE", "0.15"))
SYMBOL = "ETH/USD"

# --- Metrics (EXACT names referenced by alert rules) -------------------------
FETCH_LATENCY = Histogram(
    "adapter_fetch_latency_seconds",
    "Latency of every /price fetch, including faulted calls",
)
FETCH_ERRORS = Counter(
    "adapter_fetch_errors_total",
    "Total number of faulted /price fetches",
)

app = FastAPI(title="data-feed-adapter")


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

_rng = random.Random()
_last_price = 2000.0


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    return {"status": "ok"}


@app.get("/price")
async def price():
    global _last_price
    # One latency observation per request (success OR fault) => _count == fetches.
    with FETCH_LATENCY.time():
        if should_fault(FAULT_RATE, _rng.random()):
            # Faults are slower: base + extra injected latency.
            await asyncio.sleep(0.05 + _rng.random() * 0.05)
            FETCH_ERRORS.inc()
            log_json(event="fetch", symbol=SYMBOL, fault=True, status=503)
            return JSONResponse(status_code=503, content={"error": "upstream_fault"})

        await asyncio.sleep(0.01 + _rng.random() * 0.02)
        _last_price = next_price(_last_price, _rng)
        log_json(event="fetch", symbol=SYMBOL, price=_last_price, fault=False, status=200)
        return {"symbol": SYMBOL, "price": _last_price}
