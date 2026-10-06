"""Suíte G0 — P0-02 do Plano de Fechamento (docs/P0_CLOSURE_PLAN.md).

Prova de INTEGRAÇÃO do caminho completo num único run:
  mercado -> sinal -> engine -> posição -> saída -> P&L -> auditoria,
mais as barreiras que a auditoria externa exigiu (T1-T8). Tudo
determinístico com fakes: NÃO requer chaves de exchange — a validação
com chaves demo do OKX é o gate P0-09 (scripts/testnet_check.py --account).
"""
import json
import pathlib
import sys

import pytest

# repo raiz (para backend.*) e core já estão no path do run do módulo
sys.path.insert(0, str(pathlib.Path(__file__).parents[4]))

from execution.live.test_gateway import (FakeConnector, KillSwitch,  # noqa: E402
                                         EventStore, LiveExecutionGateway,
                                         LiveNotActivated, LiveHalted,
                                         ConnectorError, LiveRiskLimits,
                                         auth_token, activation_file,
                                         live_env, order, submit_kwargs)
from risk.live_limits import RiskLimitVeto  # noqa: E402
from execution.live.authorization import AuthorizationError  # noqa: E402
from backend.api.app import create_app  # noqa: E402
from backend.services.signals.confluence import ConfluenceSignalGenerator  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def trending_candles(n=40, base=100.0):
    candles, x = [], float(base)
    for i in range(n):
        step = 2.0 if i % 10 < 8 else -4.0
        x += step
        candles.append({"open_time": 1700000000000 + i * 300000,
                        "open": x - 1.0, "high": x + 1.0, "low": x - 2.0,
                        "close": x, "volume": 120.0 + i, "closed": True})
    return candles


class FakeMarket:
    def __init__(self, candles):
        self.candles = candles

    def fetch_candles(self, symbol="BTCUSDT", interval="5m", limit=100):
        return self.candles


def api_client(tmp_path, market=None):
    app = create_app(store_path=str(tmp_path / "e.db"),
                     market=market or FakeMarket(trending_candles()))
    return TestClient(app)


# --------------------------------------------------------------- T1 isolamento
def test_t1_direct_execution_forbidden(tmp_path):
    """Nenhuma rota fala com exchange; gateway exige autorização sempre."""
    client = api_client(tmp_path)
    paths = [r.path for r in client.app.routes if hasattr(r, "path")]
    assert not any("order" in p or "live" in p or "trade" in p
                   for p in paths), paths
    health = client.get("/v1/health").json()
    assert health["live_trading_enabled"] is False  # API nunca executa real

    # camada core: chamada direta ao executor sem autorização = proibida
    gateway, _ = _gateway(tmp_path)
    with pytest.raises(AuthorizationError) as ei:
        gateway.submit(order(), **submit_kwargs(), auth_token=None,
                       signal_id="s1")
    assert "EXECUTION_AUTH_REQUIRED" in str(ei.value)


def _gateway(tmp_path, connector=None):
    activation_file(tmp_path)
    store = EventStore(str(tmp_path / "e.db"))
    gateway = LiveExecutionGateway.build(
        store, str(tmp_path), env=live_env(),
        connector=connector or FakeConnector(),
        kill_switch=KillSwitch(str(tmp_path)))
    return gateway, store


# ------------------------------------------------------- T2 candle aberto
def test_t2_open_candle_rejected(monkeypatch):
    """Candle em formação NUNCA entra no pipeline (fail-closed)."""
    import time as _time
    from backend.services.market import coinbase_public as cp

    now = int(_time.time())
    closed_1 = [now - 3000, 90.0, 110.0, 100.0, 105.0, 10.0]   # fechado
    closed_2 = [now - 2700, 105.0, 115.0, 106.0, 112.0, 12.0]  # fechado
    forming = [now - 60, 112.0, 120.0, 113.0, 118.0, 5.0]      # EM FORMAÇÃO

    class FakeResp:
        status = 200

        def read(self):
            return json.dumps([forming, closed_2, closed_1]).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        return FakeResp()

    monkeypatch.setattr(cp.urllib.request, "urlopen", fake_urlopen)
    svc = cp.CoinbaseMarketService()
    candles = svc.fetch_candles("BTCUSDT", "5m", limit=2)
    times = [c["open_time"] for c in candles]
    assert all(c["closed"] for c in candles)
    assert int(forming[0]) * 1000 not in times  # candle aberto descartado
    assert len(candles) == 2


# ------------------------------------------------- T3 plano de saída obrigatório
def test_t3_exit_plan_required():
    """Alpha sem stop/take configurado = entrada proibida."""
    broken = ConfluenceSignalGenerator(stop_loss_pct=0.0)
    assert broken.build(trending_candles()) is None
    assert "EXIT_PLAN_REQUIRED" in broken.last_reason

    ok = ConfluenceSignalGenerator()  # padrão: stop 2% / take 4%
    signal = ok.build(trending_candles())
    assert signal is not None and signal["side"] == "buy"
    # e o plano se materializa: posição + vwap de entrada, queda de 2% -> stop
    last = trending_candles()[-1]["close"]
    entry_vwap = last * 1.05  # entrou 5% acima do preço atual
    exit_sig = ok.build_exit(trending_candles(), 0.5, entry_vwap)
    assert exit_sig is not None and exit_sig["side"] == "sell"
    assert "stop_loss" in exit_sig["exit_reason"]


# ---------------------------------------------------- T4 duplicação/idempotência
def test_t4_duplicate_correlation_id_places_exactly_one_order(tmp_path):
    from backend.api.tests.test_api import falling_candles

    mk = FakeMarket(trending_candles())   # mercado MUTÁVEL
    client = api_client(tmp_path, market=mk)

    r1 = client.post("/v1/paper/run",
                     json={"symbol": "BTCUSDT", "equity": 10000}).json()
    assert r1["outcome"] in ("filled", "partial")
    # mesma vela com posição aberta: hold, SEM segunda ordem (sem piramidação)
    r2 = client.post("/v1/paper/run",
                     json={"symbol": "BTCUSDT", "equity": 10000}).json()
    assert r2["outcome"] == "hold"
    # fecha o round-trip (queda -> trend_exit)
    mk.candles = falling_candles()
    r_exit = client.post("/v1/paper/run",
                         json={"symbol": "BTCUSDT", "equity": 10000}).json()
    assert r_exit["outcome"] in ("filled", "partial")
    # replay do MESMO cenário de entrada: correlation_id já existe
    mk.candles = trending_candles()
    r3 = client.post("/v1/paper/run",
                     json={"symbol": "BTCUSDT", "equity": 10000}).json()
    assert r3["outcome"] == "already_processed"
    store = EventStore(str(tmp_path / "e.db"))
    buys = [e for e in store.events if e["type"] == "PAPER_FILL"
            and (e["payload"] or {}).get("side") == "buy"]
    sells = [e for e in store.events if e["type"] == "PAPER_FILL"
             and (e["payload"] or {}).get("side") == "sell"]
    assert len(buys) == 1 and len(sells) == 1  # round-trip limpo: 1+1
    # 1 signal -> 1 ordem -> 1 posição, sempre; estado final zerado
    assert float(client.get("/v1/state").json()
                 ["positions"].get("BTCUSDT", 0.0)) < 1e-12
    body = client.get("/v1/audit/verify").json()
    assert body["chain_ok"] is True


# ----------------------------------------------------------- T5 limites BRL
def test_t5_brl_order_and_global_limits_block():
    limits = LiveRiskLimits(risk_currency="BRL", max_order_notional=250.0,
                            max_global_notional=1000.0,
                            max_position_notional=1000.0,
                            brl_per_usdt=5.4, fx_ts_ms=1_000_000,
                            fx_max_age_seconds=300)
    now = 1_000_000 + 60_000  # cotação fresca
    big = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
           "price": 100_000}  # 100 USD ~ R$540 > R$250
    with pytest.raises(RiskLimitVeto, match="ordem"):
        limits.check(big, 0.0, 0.0, 10_000.0, 0.0, now)
    small = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
             "price": 30_000}  # 30 USD ~ R$162 ok por ordem
    # exposição global já é expressa em BRL (moeda do risco)
    with pytest.raises(RiskLimitVeto, match="global"):
        limits.check(small, 0.0, 900.0, 10_000.0, 0.0, now)
    assert limits.check(small, 0.0, 100.0, 10_000.0, 0.0, now) is True


# ------------------------------------------------- T6 cotação FX obrigatória
def test_t6_brl_fx_quote_required_and_stale():
    sem = LiveRiskLimits(risk_currency="BRL", brl_per_usdt=None)
    ordem = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001, "price": 100.0}
    with pytest.raises(RiskLimitVeto, match="fail-closed"):
        sem.check(ordem, 0.0, 0.0, 10_000.0, 0.0, 1_000_000)
    velha = LiveRiskLimits(risk_currency="BRL", brl_per_usdt=5.4,
                           fx_ts_ms=1_000_000, fx_max_age_seconds=300)
    with pytest.raises(RiskLimitVeto, match="vencida"):
        velha.check(ordem, 0.0, 0.0, 10_000.0, 0.0, 1_000_000 + 400_000)


# ------------------------------------------------------------- T7 kill switch
def test_t7_kill_switch_active_blocks_all_orders(tmp_path):
    gateway, store = _gateway(tmp_path)
    gateway.kill_switch.engage("drill")
    with pytest.raises(LiveHalted):
        gateway.submit(order(), **submit_kwargs(),
                       auth_token=auth_token(order()), signal_id="s1")
    assert all(e["type"] != "LIVE_ORDER_PLACED" for e in store.events)


# -------------------------------------------------- T8 exchange indisponível
def test_t8_exchange_unavailable_fail_closed(tmp_path):
    gateway, store = _gateway(tmp_path, connector=FakeConnector(fail=True))
    with pytest.raises(LiveHalted):
        gateway.submit(order(), **submit_kwargs(),
                       auth_token=auth_token(order()), signal_id="s1")
    assert gateway.kill_switch.engaged() is True  # parou e travou
    types = [e["type"] for e in store.events]
    assert "KILL_SWITCH_ENGAGED" in types
