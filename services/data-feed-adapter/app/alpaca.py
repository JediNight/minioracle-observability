"""Alpaca crypto market-data client for the data-feed-adapter.

Fetches the latest quote for a crypto symbol and returns the mid price
(``(ask + bid) / 2``). Uses an ``httpx.AsyncClient`` so the outbound call is
captured as a child span by the auto-instrumented httpx integration.
"""

import os

import httpx

# Base URL is configurable so tests / alternate envs can point elsewhere.
ALPACA_DATA_URL = os.getenv("ALPACA_DATA_URL", "https://data.alpaca.markets")
QUOTES_PATH = "/v1beta3/crypto/us/latest/quotes"


def _headers() -> dict[str, str]:
    """Build Alpaca auth headers from env (never logged / never hardcoded)."""
    return {
        "APCA-API-KEY-ID": os.getenv("ALPACA_API_KEY", ""),
        "APCA-API-SECRET-KEY": os.getenv("ALPACA_SECRET_KEY", ""),
    }


async def fetch_price(client: httpx.AsyncClient, symbol: str) -> float:
    """Return the latest mid price for ``symbol`` from Alpaca crypto quotes.

    ``mid = (ap + bp) / 2`` where ``ap`` is the ask and ``bp`` the bid.

    Raises on network error, non-2xx status, or a malformed/empty response so
    the caller can fall back to the last-known-good price.
    """
    resp = await client.get(
        f"{ALPACA_DATA_URL}{QUOTES_PATH}",
        params={"symbols": symbol},
        headers=_headers(),
    )
    resp.raise_for_status()
    quote = resp.json()["quotes"][symbol]
    ask = float(quote["ap"])
    bid = float(quote["bp"])
    return (ask + bid) / 2.0
