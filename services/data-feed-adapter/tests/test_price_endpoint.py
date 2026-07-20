"""Endpoint tests for /price. Alpaca is always mocked -- no live network."""

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as m


@pytest.fixture
def client(monkeypatch):
    # Force the real-fetch path (never the injected fault) deterministically.
    monkeypatch.setattr(m, "FAULT_RATE", 0.0)
    with TestClient(m.app) as c:
        yield c


def test_price_returns_real_alpaca_mid(client, monkeypatch):
    async def fake_fetch(_client, symbol):
        assert symbol == m.SYMBOL
        return 3456.78

    monkeypatch.setattr(m, "fetch_price", fake_fetch)
    r = client.get("/price")
    assert r.status_code == 200
    assert r.json() == {"symbol": m.SYMBOL, "price": 3456.78}


def test_price_falls_back_on_upstream_error(client, monkeypatch):
    # Prime a known-good price first.
    async def good(_client, symbol):
        return 4000.0

    monkeypatch.setattr(m, "fetch_price", good)
    assert client.get("/price").json()["price"] == 4000.0

    before = m.SOURCE_FALLBACK._value.get()

    async def boom(_client, symbol):
        raise httpx.ConnectError("upstream down")

    monkeypatch.setattr(m, "fetch_price", boom)
    r = client.get("/price")
    # Graceful: still 200, serves last-known-good, no crash / 500.
    assert r.status_code == 200
    assert r.json()["price"] == 4000.0
    assert m.SOURCE_FALLBACK._value.get() == before + 1


def test_fault_injection_still_works(client, monkeypatch):
    monkeypatch.setattr(m, "FAULT_RATE", 1.0)  # always fault

    async def unused(_client, symbol):  # pragma: no cover - must not be called
        raise AssertionError("fetch_price should not run when faulting")

    monkeypatch.setattr(m, "fetch_price", unused)
    r = client.get("/price")
    assert r.status_code == 503
    assert r.json() == {"error": "upstream_fault"}
