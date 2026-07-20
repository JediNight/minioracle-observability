"""data-feed-adapter: a Chainlink-style external adapter for crypto prices.

GET /price fetches the REAL ETH/USD mid price from Alpaca (over httpx, so the
upstream call becomes a child span in the trace), with fault injection layered
on top (FAULT_RATE) and a graceful in-memory fallback to the last-known-good
price when the upstream call fails. Also exposes /healthz, /readyz, /metrics.

Metrics are recorded on EVERY /price call so the latency histogram's _count
equals the total number of fetches.
"""

import asyncio
import os
import random
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.alpaca import fetch_price
from app.obs import log_json
from app.pricing import should_fault  # kept importable for fault injection + tests

FAULT_RATE = float(os.getenv("FAULT_RATE", "0.15"))
SYMBOL = os.getenv("SYMBOL", "ETH/USD")
# Sane seed so the very first request (before any successful fetch) still serves
# a plausible price rather than 0 / None.
SEED_PRICE = float(os.getenv("SEED_PRICE", "3000"))

# --- Metrics (EXACT names referenced by alert rules) -------------------------
FETCH_LATENCY = Histogram(
    "adapter_fetch_latency_seconds",
    "Latency of every /price fetch, including faulted calls",
)
FETCH_ERRORS = Counter(
    "adapter_fetch_errors_total",
    "Total number of faulted /price fetches",
)

# --- Source-health metrics (external-adapter SLIs) ---------------------------
SOURCE_LATENCY = Histogram(
    "adapter_source_request_latency_seconds",
    "Latency of the upstream Alpaca quote request",
)
SOURCE_ERRORS = Counter(
    "adapter_source_errors_total",
    "Upstream market-data source request failures",
    ["source"],
)
SOURCE_FALLBACK = Counter(
    "adapter_source_fallback_total",
    "Number of /price responses served from the cached fallback price",
)
# Initialize the labeled child so the series is exported at 0 (visible in VM)
# even before the first upstream error.
SOURCE_ERRORS.labels(source="alpaca")

_rng = random.Random()
_last_price = SEED_PRICE
_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Create/tear down a shared httpx client for the app lifetime."""
    global _client
    _client = httpx.AsyncClient(timeout=httpx.Timeout(5.0))
    try:
        yield
    finally:
        await _client.aclose()
        _client = None


app = FastAPI(title="data-feed-adapter", lifespan=lifespan)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    return {"status": "ok"}


@app.get("/price")
async def price():
    global _last_price
    # One latency observation per request (success, fault, OR fallback) so
    # _count == total fetches.
    with FETCH_LATENCY.time():
        # Fault injection layered on top of the real feed so alerts still fire.
        if should_fault(FAULT_RATE, _rng.random()):
            await asyncio.sleep(0.05 + _rng.random() * 0.05)
            FETCH_ERRORS.inc()
            log_json(event="fetch", symbol=SYMBOL, fault=True, status=503)
            return JSONResponse(status_code=503, content={"error": "upstream_fault"})

        # Real fetch from Alpaca, with graceful fallback to last-known-good.
        try:
            with SOURCE_LATENCY.time():
                mid = await fetch_price(_client, SYMBOL)
            _last_price = mid
            log_json(
                event="fetch",
                symbol=SYMBOL,
                price=_last_price,
                source="alpaca",
                fault=False,
                status=200,
            )
        except Exception as exc:  # network / rate-limit / non-200 / bad payload
            SOURCE_ERRORS.labels(source="alpaca").inc()
            SOURCE_FALLBACK.inc()
            log_json(
                event="fetch",
                symbol=SYMBOL,
                price=_last_price,
                source="fallback",
                error=type(exc).__name__,
                fault=False,
                status=200,
            )

        return {"symbol": SYMBOL, "price": _last_price}
