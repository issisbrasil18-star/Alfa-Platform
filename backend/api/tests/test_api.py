"""API /v1 — pipeline paper ponta a ponta com mercado mockado."""
import pytest
from fastapi.testclient import TestClient

from backend.api.app import create_app


def trending_candles(n=40, base=100.0):
    """Sawtooth de alta: regime trending_up, close > EMA21 e RSI em [50,70]."""
    candles, x = [], float(base)
    for i in range(n):
        step = 2.0 if i % 10 < 8 else -4.0
        x += step
        candles.append({"open_time": 1700000000000 + i * 300000,
                        "open": x - 1.0, "high": x + 1.0, "low": x - 2.0,
                        "close": x, "volume": 120.0 + i, "closed": True})
    return candles


def flat_candles(n=40):
    return [{"open_time": 1700000000000 + i * 300000, "open": 100.0,
             "high": 100.4, "low": 99.6, "close": 100.0,
             "volume": 50.0, "closed": True} for i in range(n)]


class FakeMarket:
    def __init__(self, candles):
        self.candles = candles

    def fetch_candles(self, symbol="BTCUSDT", interval="5m", limit=100):
        return self.candles


@pytest.fixture
def client(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"),
                     market=FakeMarket(trending_candles()))
    return TestClient(app)


def test_health_paper_only(client):
    body = client.get("/v1/health").json()
    assert body["mode"] == "PAPER" and body["live_trading_enabled"] is False
    assert body["components"]["event_store"]["chain_ok"] is True


def test_paper_run_full_chain(client):
    body = client.post("/v1/paper/run",
                       json={"symbol": "BTCUSDT", "equity": 10000}).json()
    assert body["outcome"] in ("filled", "partial")
    assert body["signal_generated"] is True
    assert body["live_trading_enabled"] is False
    assert "PAPER_ORDER" in body["events"] and "PAPER_FILL" in body["events"]


def test_rerun_is_idempotent_already_processed(client):
    first = client.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    second = client.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert first["correlation_id"] == second["correlation_id"]
    assert second["outcome"] == "already_processed"


def test_no_signal_on_ranging_market(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"),
                     market=FakeMarket(flat_candles()))
    body = TestClient(app).post("/v1/paper/run",
                                json={"symbol": "BTCUSDT"}).json()
    assert body["outcome"] == "no_signal"
    assert body["signal_generated"] is False
    assert body["reason"]


def test_events_and_chain(client):
    client.post("/v1/paper/run", json={"symbol": "BTCUSDT"})
    listing = client.get("/v1/events").json()
    assert listing["total"] > 0
    assert any(e["type"] == "PAPER_FILL" for e in listing["events"])
    corr = client.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()["correlation_id"]
    chain = client.get(f"/v1/events/{corr}").json()
    assert chain["count"] > 0
    assert client.get("/v1/events/nao-existe").status_code == 404


def test_state_and_audit(client):
    client.post("/v1/paper/run", json={"symbol": "BTCUSDT"})
    state = client.get("/v1/state").json()
    assert state["positions"].get("BTCUSDT", 0) > 0
    assert len(state["state_hash"]) == 64
    audit = client.get("/v1/audit/verify").json()
    assert audit["chain_ok"] is True and audit["event_count"] > 0


def test_root_lists_endpoints_paper_only(client):
    body = client.get("/").json()
    assert body["live_trading_enabled"] is False
    assert "/v1/paper/run" in body["endpoints"]
