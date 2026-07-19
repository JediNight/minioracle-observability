import httpx
import pytest

from app.observe import Observation, observe

ADAPTER = "http://adapter.test:8000"


class FakeResponse:
    def __init__(self, status_code: int, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error", request=None, response=None
            )

    def json(self):
        return self._payload


class ScriptedClient:
    """A stand-in for httpx.AsyncClient that replays a scripted list of behaviors.

    Each behavior is either a FakeResponse to return or an Exception to raise.
    """

    def __init__(self, behaviors):
        self._behaviors = list(behaviors)
        self.calls = 0

    async def get(self, url, *args, **kwargs):
        behavior = self._behaviors[self.calls]
        self.calls += 1
        if isinstance(behavior, Exception):
            raise behavior
        return behavior


async def test_success_returns_observation_with_price():
    client = ScriptedClient([FakeResponse(200, {"symbol": "ETH/USD", "price": 1999.5})])
    obs = await observe(client, ADAPTER, "oracle-node-0")
    assert isinstance(obs, Observation)
    assert obs.node_id == "oracle-node-0"
    assert obs.price == 1999.5
    assert obs.ts > 0
    assert client.calls == 1


async def test_two_failures_return_none_miss():
    client = ScriptedClient([FakeResponse(503), FakeResponse(500)])
    obs = await observe(client, ADAPTER, "oracle-node-1")
    assert obs is None
    assert client.calls == 2  # tried once, retried once, then gave up


async def test_raising_client_twice_returns_none():
    client = ScriptedClient(
        [httpx.ConnectError("boom"), httpx.ConnectError("boom")]
    )
    obs = await observe(client, ADAPTER, "oracle-node-2")
    assert obs is None
    assert client.calls == 2


async def test_fail_once_then_succeed_returns_observation():
    client = ScriptedClient(
        [httpx.ConnectError("transient"), FakeResponse(200, {"price": 2010.0})]
    )
    obs = await observe(client, ADAPTER, "oracle-node-3")
    assert obs is not None
    assert obs.price == 2010.0
    assert client.calls == 2
