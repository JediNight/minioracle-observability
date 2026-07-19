"""oracle-node: an independent node that observes the data-feed-adapter.

GET /observe fetches one price from the adapter over httpx (so OTel trace
context propagates via httpx instrumentation) and returns the Observation JSON,
or 204 on a miss. Also exposes /healthz, /readyz, /metrics.
"""

import contextlib
import os

import httpx
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from app.obs import log_json
from app.observe import observe

ADAPTER_URL = os.getenv("ADAPTER_URL", "http://data-feed-adapter.minioracle.svc:8000")
NODE_ID = os.getenv("HOSTNAME", "oracle-node-unknown")

OBSERVATIONS = Counter(
    "oracle_node_observations_total",
    "oracle-node observation attempts by result",
    ["result"],
)

_client: httpx.AsyncClient | None = None


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    global _client
    _client = httpx.AsyncClient(timeout=httpx.Timeout(5.0))
    log_json(event="startup", node_id=NODE_ID, adapter_url=ADAPTER_URL)
    yield
    if _client is not None:
        await _client.aclose()


app = FastAPI(title="oracle-node", lifespan=lifespan)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    return {"status": "ok" if _client is not None else "starting"}


@app.get("/observe")
async def observe_endpoint():
    obs = await observe(_client, ADAPTER_URL, NODE_ID)
    if obs is None:
        OBSERVATIONS.labels(result="miss").inc()
        log_json(event="observe", node_id=NODE_ID, miss=True)
        return Response(status_code=204)
    OBSERVATIONS.labels(result="ok").inc()
    log_json(event="observe", node_id=NODE_ID, price=obs.price)
    return {"node_id": obs.node_id, "price": obs.price, "ts": obs.ts}
