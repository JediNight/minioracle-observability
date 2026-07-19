"""Observation logic for an oracle-node (client injected for testability)."""

import time
from dataclasses import dataclass


@dataclass
class Observation:
    node_id: str
    price: float
    ts: float


async def observe(client, adapter_url: str, node_id: str) -> "Observation | None":
    """Fetch one price from the adapter.

    Calls ``GET {adapter_url}/price``. On success returns an Observation.
    On error it retries ONCE (two attempts total); if both fail it returns
    None (a "miss"). The httpx-like client is injected so this is unit-testable
    without a network.
    """
    url = f"{adapter_url}/price"
    for _attempt in range(2):
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            price = float(resp.json()["price"])
            return Observation(node_id=node_id, price=price, ts=time.time())
        except Exception:
            continue
    return None
