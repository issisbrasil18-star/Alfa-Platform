"""Gateway live — defesa em profundidade, fail-closed em cada camada."""
import json

import pytest

from core.event_store.event_store import EventStore
from execution.live.connector import ConnectorError
from execution.live.gateway import (ACTIVATION_CONFIRM, ENV_API_KEY,
                                    ENV_API_SECRET, ENV_LIVE_FLAG,
                                    LiveExecutionGateway, LiveHalted,
                                    LiveNotActivated)
from execution.live.authorization import ExecutionAuthorization
from execution.live.kill_switch import KillSwitch
from risk.live_limits import LiveRiskLimits


def activation_file(state_dir):
    (state_dir / "live_activation.json").write_text(json.dumps({
        "activated_by": "Ronal", "activated_at": "2026-10-01T00:00:00Z",
        "exchange": "binance_spot_testnet", "confirm": ACTIVATION_CONFIRM,
        "max_order_notional": 100.0, "max_global_notional": 500.0}))


AUTH_KEY = "test-auth-signing-key"


def live_env():
    return {ENV_LIVE_FLAG: "1", ENV_API_KEY: "k", ENV_API_SECRET: "s",
            "ALFA_AUTH_SIGNING_KEY": AUTH_KEY}


def auth_token(order, mode="DEMO", ttl=600, signal_id="sig-1",
               qty=None, symbol=None, side=None, price_limit=None):
    """Emite a autorização que o Risk Governor assinaria no fluxo real."""
    return ExecutionAuthorization.issue(
        signing_key=AUTH_KEY, correlation_id="corr-1",
        signal_id=signal_id, risk_decision_id="risk-1",
        symbol=symbol or order["symbol"], side=side or order["side"],
        qty=order["qty"] if qty is None else qty,
        mode=mode, decision_payload={"approved": True},
        price_limit=price_limit, ttl_seconds=ttl)


class FakeConnector:
    def __init__(self, status="NEW", fail=False):
        self.status = status
        self.fail = fail
        self.calls = []

    def place_limit_order(self, symbol, side, qty, price, cli):
        self.calls.append(("place", cli))
        if self.fail:
            raise ConnectorError("boom")
        return {"orderId": 111, "status": self.status}

    def place_market_order(self, symbol, side, qty, cli):
        self.calls.append(("place-mkt", cli))
        return {"orderId": 222, "status": self.status}

    def get_order(self, symbol, cli):
        self.calls.append(("get", cli))
        return {"orderId": 111, "status": self.status, "executedQty": "0"}


def build(tmp_path, env=None, connector=None, limits=None,
         with_activation=True):
    if with_activation:
        activation_file(tmp_path)
    store = EventStore(str(tmp_path / "e.db"))
    gateway = LiveExecutionGateway.build(
        store, str(tmp_path), env=env if env is not None else live_env(),
        connector=connector or FakeConnector(),
        kill_switch=KillSwitch(str(tmp_path)),
        risk_limits=limits)
    return gateway, store


def order(notional=50.0):
    return {"symbol": "BTCUSDT", "side": "BUY", "qty": notional / 50000,
            "price": 50000, "type": "LIMIT"}


def submit_kwargs(now=1_000_000):
    return dict(position_notional=0.0, global_notional=0.0, equity=10000.0,
                day_pnl=0.0, now_ms=now)


# ------------------------------------------------------------- ativação (G9)
def test_inactive_without_env_flag(tmp_path):
    with pytest.raises(LiveNotActivated):
        build(tmp_path, env={})


def test_inactive_without_activation_file(tmp_path):
    with pytest.raises(LiveNotActivated):
        build(tmp_path, env=live_env(), with_activation=False)


def test_inactive_without_credentials(tmp_path):
    activation_file(tmp_path)
    env = live_env(); env[ENV_API_KEY] = ""
    with pytest.raises(LiveNotActivated):
        build(tmp_path, env=env)


def test_activation_requires_explicit_confirm(tmp_path):
    activation_file(tmp_path)
    (tmp_path / "live_activation.json").write_text(json.dumps({
        "activated_by": "x", "activated_at": "now",
        "exchange": "binance_spot_testnet", "confirm": "vamos que vamos",
        "max_order_notional": 100, "max_global_notional": 500}))
    with pytest.raises(LiveNotActivated):
        build(tmp_path, with_activation=False)


# ------------------------------------------------------------- kill switch (G4)
def test_halted_when_kill_switch_engaged(tmp_path):
    gateway, _ = build(tmp_path)
    gateway.kill_switch.engage("manual")
    with pytest.raises(LiveHalted):
        gateway.submit(order(), signal_id="s1", intent="entry",
                       **submit_kwargs(), auth_token=auth_token(order()))


# ------------------------------------------------------------- limites (G3)
def test_risk_veto_records_event_without_order(tmp_path):
    fc = FakeConnector()
    gateway, store = build(tmp_path, connector=fc,
                          limits=LiveRiskLimits(max_order_notional=10,
                                                 max_global_notional=10))
    res = gateway.submit(order(), signal_id="s1", intent="entry", **submit_kwargs(),
                         auth_token=auth_token(order()))
    assert res["outcome"] == "risk_veto"
    assert fc.calls == []  # nunca chegou à exchange
    assert store.events[0]["type"] == "LIVE_RISK_VETO"


# ------------------------------------------------------------- fluxo e idempotência
def test_place_happy_path_and_idempotent_resubmit(tmp_path):
    fc = FakeConnector()
    gateway, store = build(tmp_path, connector=fc)
    r1 = gateway.submit(order(), signal_id="s1", intent="entry", **submit_kwargs(),
                        auth_token=auth_token(order()))
    assert r1["outcome"] == "placed" and r1["exchange_order_id"] == 111
    assert store.events[-1]["type"] == "LIVE_ORDER_PLACED"
    r2 = gateway.submit(order(), signal_id="s1", intent="entry",
                        **submit_kwargs(2_000_000),
                        auth_token=auth_token(order()))
    assert r2["outcome"] == "already_placed" and len(fc.calls) == 1
    # intents diferentes geram client_order_id diferente
    r3 = gateway.submit(order(), signal_id="s1", intent="add",
                        **submit_kwargs(3_000_000),
                        auth_token=auth_token(order()))
    assert r3["outcome"] == "placed" and len(fc.calls) == 2


def test_connector_error_engages_kill_switch(tmp_path):
    gateway, store = build(tmp_path, connector=FakeConnector(fail=True))
    with pytest.raises(LiveHalted):
        gateway.submit(order(), signal_id="s1", intent="entry",
                       **submit_kwargs(), auth_token=auth_token(order()))
    assert gateway.kill_switch.engaged() is True
    assert any(e["type"] == "KILL_SWITCH_ENGAGED" for e in store.events)


# ------------------------------------------------------------- reconciliação (G2)
def test_reconcile_ok_and_mismatch_halts(tmp_path):
    fc = FakeConnector(status="NEW")
    gateway, store = build(tmp_path, connector=fc)
    gateway.submit(order(), signal_id="s1", intent="entry",
                   **submit_kwargs(), auth_token=auth_token(order()))
    assert gateway.reconcile("BTCUSDT",
                             gateway.client_order_id("BTCUSDT", "s1", "entry")
                             )["mismatch"] is False
    fc.status = "REJECTED"  # divergiu para um estado grave
    res = gateway.reconcile("BTCUSDT",
                            gateway.client_order_id("BTCUSDT", "s1", "entry"))
    assert res["mismatch"] is True
    assert gateway.kill_switch.engaged() is True  # halt automático
    types = [e["type"] for e in store.events]
    assert "LIVE_RECONCILIATION" in types and "KILL_SWITCH_ENGAGED" in types


def test_reconcile_rejects_orphan_exchange_order(tmp_path):
    gateway, _ = build(tmp_path)
    with pytest.raises(ConnectorError):
        gateway.reconcile("BTCUSDT", "ALFA-unknown")


def test_brl_env_flow_vetoes_without_fx(tmp_path):
    """R$ 1.000 de limite global em BRL exige cotação; sem ela, veto."""
    env = live_env()
    env["ALFA_RISK_CURRENCY"] = "BRL"
    env["ALFA_FX_BRL_PER_USDT"] = ""  # sem cotação
    activation_file(tmp_path)
    store = EventStore(str(tmp_path / "e.db"))
    from risk.live_limits import RiskLimitVeto
    gateway = LiveExecutionGateway.build(
        store, str(tmp_path), env=env, connector=FakeConnector(),
        kill_switch=KillSwitch(str(tmp_path)))
    res = gateway.submit(order(), signal_id="s1", intent="entry",
                         position_notional=0.0, global_notional=0.0,
                         equity=10000.0, day_pnl=0.0, now_ms=1_000_000,
                         auth_token=auth_token(order()))
    assert res["outcome"] == "risk_veto"
    assert "fail-closed" in res["reason"]


def test_exchange_selection_env_fail_closed(tmp_path):
    """ALFA_EXCHANGE inválido nunca constrói gateway; okx exige passphrase."""
    from execution.live.gateway import (LiveExecutionGateway,
                                        LiveNotActivated)

    activation_file(tmp_path)
    store = EventStore(str(tmp_path / "e.db"))

    # exchange inválido = fail-closed
    with pytest.raises(LiveNotActivated) as ei:
        LiveExecutionGateway.build(store, str(tmp_path),
                                   env={**live_env(), "ALFA_EXCHANGE": "ftx"},
                                   kill_switch=KillSwitch(str(tmp_path)))
    assert "inválido" in str(ei.value)

    # okx sem passphrase no ambiente = fail-closed
    with pytest.raises(ConnectorError):
        LiveExecutionGateway.build(store, str(tmp_path),
                                   env={**live_env(), "ALFA_EXCHANGE": "okx"},
                                   kill_switch=KillSwitch(str(tmp_path)))


# ----------------------------------------------------- P0-01: autorização (G3)
def test_submit_without_token_raises_and_audits(tmp_path):
    """Chamada direta sem autorização = EXECUTION_AUTH_REQUIRED, auditada."""
    from execution.live.authorization import AuthorizationError
    gateway, store = build(tmp_path)
    with pytest.raises(AuthorizationError) as ei:
        gateway.submit(order(), **submit_kwargs(), auth_token=None,
                       signal_id="s1")
    assert "EXECUTION_AUTH_REQUIRED" in str(ei.value)
    types = [e["type"] for e in store.events]
    assert "LIVE_AUTH_REJECTED" in types
    assert "LIVE_ORDER_PLACED" not in types  # nada chegou perto da exchange


def test_submit_with_tampered_token_never_places(tmp_path):
    from execution.live.authorization import AuthorizationError
    gateway, store = build(tmp_path)
    with pytest.raises(AuthorizationError):
        gateway.submit(order(), **submit_kwargs(),
                       auth_token=auth_token(order()) + "x", signal_id="s1")
    assert all(e["type"] != "LIVE_ORDER_PLACED" for e in store.events)


def test_build_requires_auth_signing_key(tmp_path):
    """Sem ALFA_AUTH_SIGNING_KEY o gateway nem constrói (fail-closed)."""
    env = live_env()
    del env["ALFA_AUTH_SIGNING_KEY"]
    activation_file(tmp_path)
    store = EventStore(str(tmp_path / "e.db"))
    with pytest.raises(LiveNotActivated):
        LiveExecutionGateway.build(store, str(tmp_path), env=env,
                                    connector=FakeConnector(),
                                    kill_switch=KillSwitch(str(tmp_path)))


def test_auth_mode_mismatch_rejected(tmp_path):
    """Token DEMO não executa num gateway LIVE (e vice-versa)."""
    from execution.live.authorization import AuthorizationError
    gateway, _ = build(tmp_path)  # activation exchange = testnet -> DEMO
    assert gateway.mode == "DEMO"
    with pytest.raises(AuthorizationError) as ei:
        gateway.submit(order(), **submit_kwargs(),
                       auth_token=auth_token(order(), mode="LIVE"),
                       signal_id="s1")
    assert "MODE_MISMATCH" in str(ei.value)


# ------------------------------- P0-06: reconcile_all (startup + contínuo)
class ListingFakeConnector(FakeConnector):
    """Conector com list_open_orders p/ detecção de órfãs remotas."""

    def __init__(self, status="NEW", open_orders=None, **kw):
        super().__init__(status=status, **kw)
        self.open_orders = open_orders or []

    def list_open_orders(self):
        return self.open_orders


def _place(gateway):
    return gateway.submit(order(), signal_id="s1", intent="entry",
                          **submit_kwargs(), auth_token=auth_token(order()))


def test_reconcile_all_startup_ok(tmp_path):
    gateway, store = build(
        tmp_path, connector=ListingFakeConnector(status="NEW"))
    assert _place(gateway)["outcome"] == "placed"
    report = gateway.reconcile_all()
    assert report["checked"] == 1 and report["halted"] is False
    assert report["mismatches"] == 0
    assert any(e["type"] == "LIVE_RECONCILIATION" for e in store.events)


def test_reconcile_all_startup_orphan_halts_before_new_orders(tmp_path):
    """Ordem remota órfã: halt ANTES de qualquer nova ordem (PASS P0-06)."""
    gateway, store = build(tmp_path, connector=ListingFakeConnector(
        status="NEW",
        open_orders=[{"clientOrderId": "ALFA-ORPHAN-1", "status": "NEW"}]))
    report = gateway.reconcile_all()
    assert report["halted"] is True
    assert gateway.kill_switch.engaged() is True
    assert any(e["type"] == "LIVE_ORPHAN_ORDER_DETECTED" for e in store.events)
    # alerta registrado e ZERO novas ordens saem depois do halt
    with pytest.raises(LiveHalted):
        _place(gateway)


def test_reconcile_all_mismatch_halts_and_audits(tmp_path):
    gateway, store = build(tmp_path)
    assert _place(gateway)["outcome"] == "placed"
    gateway.connector.status = "REJECTED"  # divergência grave no remoto
    report = gateway.reconcile_all()
    assert report["halted"] is True and report["mismatches"] >= 1
    assert gateway.kill_switch.engaged() is True
    types = [e["type"] for e in store.events]
    assert "LIVE_RECONCILIATION" in types and "KILL_SWITCH_ENGAGED" in types


def test_reconcile_all_skips_duplicate_local_views(tmp_path):
    """Idempotência local: várias visões da mesma ordem = 1 check."""
    gateway, store = build(tmp_path, connector=ListingFakeConnector())
    assert _place(gateway)["outcome"] == "placed"
    assert _place(gateway)["outcome"] == "already_placed"  # mesma ordem
    report = gateway.reconcile_all()
    assert report["checked"] == 1
