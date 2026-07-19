"""aggregator: the OCR leader. Runs rounds, fans out to oracle-nodes, computes
the answer, and exposes oracle SLIs as Prometheus metrics.

Each round opens a manual root span "oracle_round"; the concurrent httpx calls
to each node become child spans (context propagates via httpx instrumentation),
so Tempo shows one aggregator -> node -> adapter trace.
"""

import asyncio
import contextlib
import os
import time

import httpx
from fastapi import FastAPI, Response
from opentelemetry import trace
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, Histogram, generate_latest

from app.aggregate import aggregate
from app.obs import log_json

ROUND_INTERVAL = float(os.getenv("ROUND_INTERVAL", "10"))
NODE_COUNT = int(os.getenv("NODE_COUNT", "3"))
QUORUM = int(os.getenv("QUORUM", "2"))
# Ordinal (StatefulSet) DNS: each node pod is addressed directly, not via one
# load-balanced Service, so we collect NODE_COUNT independent observations.
NODE_DNS_TEMPLATE = os.getenv(
    "NODE_DNS_TEMPLATE",
    "http://oracle-node-{i}.oracle-node.minioracle.svc:8000",
)
# DB write path (M8): when enabled, each successful round INSERTs one row into
# public.oracle_answers, which Debezium streams to Kafka -> Iceberg -> MinIO.
DB_ENABLED = os.getenv("DB_ENABLED", "false").lower() == "true"
PGHOST = os.getenv("PGHOST", "postgres.datalake.svc")
PGPORT = int(os.getenv("PGPORT", "5432"))
PGDATABASE = os.getenv("PGDATABASE", "oracle")
PGUSER = os.getenv("PGUSER", "postgres")
PGPASSWORD = os.getenv("PGPASSWORD", "postgres")
SYMBOL = os.getenv("ORACLE_SYMBOL", "ETH/USD")

tracer = trace.get_tracer(__name__)

# --- Metrics (EXACT names referenced by alert rules) -------------------------
ORACLE_PRICE = Gauge("oracle_price", "Latest aggregated (median) oracle price")
ROUND_DEVIATION = Gauge(
    "oracle_round_deviation_pct", "Price deviation across nodes in the last round"
)
NODES_RESPONDED = Gauge(
    "oracle_nodes_responded", "Number of nodes that responded in the last round"
)
ROUND_DURATION = Histogram(
    "oracle_round_duration_seconds", "Wall-clock duration of an oracle round"
)

_last_success_ts = time.time()

FEED_STALENESS = Gauge(
    "oracle_feed_staleness_seconds", "Seconds since the last successful round"
)
# set_function keeps staleness growing live between successful rounds.
FEED_STALENESS.set_function(lambda: time.time() - _last_success_ts)

_client: httpx.AsyncClient | None = None
_round_task: asyncio.Task | None = None
_pool = None  # asyncpg.Pool | None — created at startup when DB_ENABLED


async def _db_insert(result) -> None:
    """Best-effort INSERT of one round into oracle_answers.

    Never raises: a DB hiccup must not stall or crash the round loop. The write
    is skipped when DB is disabled, the pool is absent, or quorum was not met.
    """
    if not DB_ENABLED or _pool is None or not result.quorum_met:
        return
    try:
        async with _pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO oracle_answers "
                "(symbol, price, deviation_pct, nodes_responded) "
                "VALUES ($1, $2, $3, $4)",
                SYMBOL,
                result.price,
                result.deviation_pct,
                result.nodes_responded,
            )
    except Exception as exc:  # best-effort: log and move on
        log_json(event="db_insert_error", error=str(exc))


async def _observe_node(i: int) -> float | None:
    """Call one node's /observe by ordinal DNS; return its price or None (miss)."""
    url = NODE_DNS_TEMPLATE.format(i=i) + "/observe"
    try:
        resp = await _client.get(url)
        if resp.status_code == 204:
            return None
        resp.raise_for_status()
        return float(resp.json()["price"])
    except Exception:
        return None


async def run_round() -> None:
    global _last_success_ts
    start = time.perf_counter()
    with tracer.start_as_current_span("oracle_round"):
        # Fan out to every node concurrently on the shared client so trace
        # context propagates and each call is a child span of oracle_round.
        results = await asyncio.gather(
            *[_observe_node(i) for i in range(NODE_COUNT)]
        )
        prices = [p for p in results if p is not None]
        result = aggregate(prices, quorum=QUORUM)

        ORACLE_PRICE.set(result.price)
        ROUND_DEVIATION.set(result.deviation_pct)
        NODES_RESPONDED.set(result.nodes_responded)
        duration = time.perf_counter() - start
        ROUND_DURATION.observe(duration)

        if result.quorum_met:
            _last_success_ts = time.time()

        # Persist the published answer (best-effort; never crashes the round).
        await _db_insert(result)

        log_json(
            event="round",
            price=result.price,
            deviation_pct=result.deviation_pct,
            nodes_responded=result.nodes_responded,
            quorum_met=result.quorum_met,
            duration_s=duration,
        )


async def _round_loop() -> None:
    while True:
        try:
            await run_round()
        except Exception as exc:  # never let one bad round kill the ticker
            log_json(event="round_error", error=str(exc))
        await asyncio.sleep(ROUND_INTERVAL)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    global _client, _round_task, _pool
    _client = httpx.AsyncClient(timeout=httpx.Timeout(5.0))
    if DB_ENABLED:
        # Best-effort pool creation — a DB outage must not block startup or rounds.
        try:
            import asyncpg

            _pool = await asyncpg.create_pool(
                host=PGHOST,
                port=PGPORT,
                database=PGDATABASE,
                user=PGUSER,
                password=PGPASSWORD,
                min_size=1,
                max_size=4,
            )
            log_json(event="db_pool_ready", host=PGHOST, database=PGDATABASE)
        except Exception as exc:
            _pool = None
            log_json(event="db_pool_error", error=str(exc))
    _round_task = asyncio.create_task(_round_loop())
    log_json(event="startup", node_count=NODE_COUNT, round_interval=ROUND_INTERVAL)
    yield
    _round_task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await _round_task
    await _client.aclose()
    if _pool is not None:
        await _pool.close()


app = FastAPI(title="aggregator", lifespan=lifespan)


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    ready = _round_task is not None and not _round_task.done()
    return {"status": "ok" if ready else "starting"}
