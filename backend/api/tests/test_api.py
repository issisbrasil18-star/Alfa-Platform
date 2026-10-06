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


def test_rerun_with_open_position_holds_no_duplicate(client):
    """Com posição aberta e mesma vela: hold — nenhuma ordem duplicada."""
    first = client.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert first["outcome"] in ("filled", "partial")
    second = client.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert second["outcome"] == "hold"
    assert second["position"] > 0
    orders = client.get("/v1/events", params={"limit": 1000}).json()
    buys = [e for e in orders["events"]
            if e["type"] == "PAPER_FILL"]  # sells ainda não existem
    assert len(buys) == 1  # nenhum fill duplicado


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
    corr = client.get("/v1/events", params={"limit": 1000}).json()["events"][0]["correlation_id"]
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


# ------------------------------------------------------------- round-trip (exit)
def falling_candles(n=40, base=200.0):
    """Queda clara: regime trending_down, close abaixo da EMA21."""
    candles, x = [], float(base)
    for i in range(n):
        x -= 2.0
        candles.append({"open_time": 1700000000000 + i * 300000,
                        "open": x + 1.0, "high": x + 2.0, "low": x - 1.0,
                        "close": x, "volume": 120.0 + i, "closed": True})
    return candles


def test_round_trip_buy_then_exit_sell(tmp_path):
    mk = FakeMarket(trending_candles())
    app = create_app(store_path=str(tmp_path / "e.db"), market=mk)
    c = TestClient(app)

    buy = c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert buy["outcome"] in ("filled", "partial")
    assert buy["fill"]["side"] == "buy"

    # mesmo cenário de alta: posição aberta, sem regra de saída → hold
    hold = c.post("/v1/paper/run", json={"symbol": "BTCUSDT",
                                         "equity": 10000}).json()
    assert hold["outcome"] in ("already_processed", "hold")
    if hold["outcome"] == "hold":
        assert hold["position"] > 0 and hold["entry_vwap"] is not None

    # mercado vira: queda dispara saída (stop ou quebra de tendência)
    mk.candles = falling_candles(base=250.0)
    sell = c.post("/v1/paper/run", json={"symbol": "BTCUSDT",
                                         "equity": 10000}).json()
    assert sell["signal_generated"] is True
    assert sell["outcome"] in ("filled", "partial")
    assert sell["fill"]["side"] == "sell"
    assert sell.get("exit_reason")

    # posição zerada: estado é a verdade, não o cache do engine
    state = c.get("/v1/state").json()
    assert state["positions"].get("BTCUSDT", 0.0) == 0.0


def test_exit_then_reentry_cycle(tmp_path):
    mk = FakeMarket(trending_candles())
    app = create_app(store_path=str(tmp_path / "e.db"), market=mk)
    c = TestClient(app)
    assert c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()["outcome"] in ("filled", "partial")
    mk.candles = falling_candles(base=250.0)
    assert c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()["fill"]["side"] == "sell"
    # mercado volta a subir: pode comprar de novo (round-trip 2 começa)
    mk.candles = trending_candles(base=90.0)  # candles NOVOS, novo ciclo
    rebuy = c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert rebuy["outcome"] in ("filled", "partial", "no_signal")
    if rebuy.get("fill"):
        assert rebuy["fill"]["side"] == "buy"


# ------------------------- P0-03: round-trip com ExitEngine formal
def test_round_trip_reaches_pnl_final(tmp_path):
    mk = FakeMarket(trending_candles())
    app = create_app(store_path=str(tmp_path / "e.db"), market=mk)
    c = TestClient(app)

    buy = c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert buy["outcome"] in ("filled", "partial")
    assert buy["exit_state"] == "OPEN"

    # tese intacta: hold, estado segue OPEN
    hold = c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert hold["outcome"] == "hold" and hold["exit_state"] == "OPEN"

    # queda -> saída fecha o round-trip inteiro até PNL_FINAL
    mk.candles = falling_candles()
    sell = c.post("/v1/paper/run", json={"symbol": "BTCUSDT"}).json()
    assert sell["outcome"] in ("filled", "partial")
    # prioridade determinística: stop 2% > take 4% > tendência — com
    # queda abrupta o STOP_LOSS dispara primeiro; sempre um enum canônico
    from core.exit_engine import EXIT_REASONS
    assert sell["exit_reason_code"] in EXIT_REASONS
    assert sell["exit_reason_code"] in ("STOP_LOSS", "INVALIDATION")
    assert sell["round_trip"]["exit_state"] == "PNL_FINAL"
    assert sell["round_trip"]["exit_price"] > 0
    # entrada e saída conhecidas: pnl por unidade é determinístico
    assert sell["round_trip"]["pnl_per_unit"] == round(
        sell["round_trip"]["exit_price"] - sell["round_trip"]["entry_vwap"], 10)
    # posição zerada: estado do ciclo é terminal
    state = c.get("/v1/state").json()
    assert state["positions"].get("BTCUSDT", 0.0) < 1e-12


def test_exit_engine_rejects_invalid_flow(tmp_path):
    """Estado fora do enum / transição inválida nunca passa (fail-closed)."""
    from core.exit_engine import ExitEngine, ExitEngineError
    with pytest.raises(ExitEngineError):
        ExitEngine().transition("x", "OPEN")           # SIGNAL -> OPEN direto
    with pytest.raises(ExitEngineError):
        ExitEngine().set_state("x", "MAYBE")          # estado inventado


# ------------------------- P0-07: /v1/ops com alertas
class FreshCacheMarket(FakeMarket):
    """FakeMarket com cache local fresco: /v1/ops sem alerta de mercado."""
    def __init__(self, candles):
        super().__init__(candles)
        import time
        self._cache = {("BTCUSDT", "5m", 100): (
            time.time(), candles)}


def test_ops_endpoint_fields_and_alerts(tmp_path):
    mk = FreshCacheMarket(trending_candles())
    app = create_app(store_path=str(tmp_path / "o.db"), market=mk)
    c = TestClient(app)
    ops = c.get("/v1/ops").json()
    for key in ("mode", "live_trading_enabled", "uptime_seconds",
                "health", "kill_switch", "market", "orders", "positions",
                "exposure", "reconciliation", "alerts"):
        assert key in ops, f"campo faltando no /v1/ops: {key}"
    assert ops["mode"] == "PAPER"
    assert ops["live_trading_enabled"] is False
    assert ops["health"]["chain_ok"] is True
    assert isinstance(ops["alerts"], list)
    # sadio: nenhum alerta
    assert ops["alerts"] == []


def test_ops_market_stale_becomes_alert(tmp_path):
    class StaleMarket:
        def __init__(self):
            self._cache = {}
        def fetch_candles(self, **kw):
            return []
    app = create_app(store_path=str(tmp_path / "o2.db"),
                     market=StaleMarket())
    c = TestClient(app)
    ops = c.get("/v1/ops").json()
    codes = [a["code"] for a in ops["alerts"]]
    assert "MARKET_NO_DATA" in codes  # cache vazio = alerta, não silêncio
