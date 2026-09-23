"""RC 0.7/1.0 — Unified Quant Engine: path governado ponta a ponta."""
import pytest

from alpha.passport.passport import AlphaPassport
from alpha.registry import AlphaRegistry
from core.event_store.event_store import EventStore
from research.quant_engine import QuantEngine, QuantEngineError
from risk.governor import RiskGovernor

from tests.test_alpha_governance import complete_evidence

CANDLE = {"high": 61000, "low": 59000, "close": 60000, "volume": 500, "closed": True}


def validated_passport():
    return AlphaPassport(
        alpha_id="alpha-1", strategy_id="tribot.trend_hunter",
        hypothesis="momentum", run_id="r1", dataset_id="d1", config_id="c1",
        evidence=complete_evidence(), validation_status="VALIDATED")


def signal(**kw):
    base = {"alpha_id": "alpha-1", "signal_id": "s1", "instrument": "BTCUSDT",
            "side": "buy", "strength": 0.5, "qty": 0.01}
    base.update(kw)
    return base


def engine_with(store, registry=None, risk=None):
    return QuantEngine(store, registry=registry or AlphaRegistry(),
                       risk_governor=risk or RiskGovernor())


def test_validated_passport_reaches_paper_fill(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    reg = AlphaRegistry(); reg.register(validated_passport())
    engine = engine_with(store, reg)
    out = engine.run(signal(), CANDLE, equity=10_000)
    assert out["outcome"] in ("filled", "partial")
    assert out["fill"]["qty"] > 0
    # posição só muda com fill simulado aceito
    assert engine.positions["BTCUSDT"] > 0
    # cadeia completa com correlation_id
    types = [e["type"] for e in out["events"]]
    assert types == ["CANDLE_VALIDATED", "SIGNAL_GATE", "PORTFOLIO_PROPOSAL",
                     "RISK_DECISION", "PAPER_ORDER", "PAPER_FILL"]
    assert all(e["correlation_id"] == out["correlation_id"] for e in out["events"])
    # PAPER_FILL é evento de estado do State Engine
    assert store.by_type("PAPER_FILL")


def test_unvalidated_passport_cannot_create_paper_order(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    reg = AlphaRegistry()
    reg.register(AlphaPassport("alpha-1", "s", "h", "", "", "", {},
                              validation_status="VALIDATED"))  # sem evidência
    engine = engine_with(store, reg)
    out = engine.run(signal(), CANDLE)
    assert out["outcome"] == "rejected_no_validated_passport"
    assert not store.by_type("PAPER_ORDER")   # research não gera ordem paper
    assert engine.positions == {}
    assert "PAPER_ORDER" not in [e["type"] for e in out["events"]]


def test_open_candle_rejected_at_boundary(tmp_path):
    store = EventStore()
    reg = AlphaRegistry(); reg.register(validated_passport())
    engine = engine_with(store, reg)
    open_candle = dict(CANDLE, closed=False)
    out = engine.run(signal(), open_candle)
    assert out["outcome"] == "rejected_open_candle"
    assert [e["type"] for e in out["events"]] == ["CANDLE_VALIDATED"]


def test_naked_short_blocked_spot_semantics(tmp_path):
    store = EventStore()
    reg = AlphaRegistry(); reg.register(validated_passport())
    engine = engine_with(store, reg)
    out = engine.run(signal(side="sell", qty=5.0), CANDLE)
    assert out["outcome"] == "rejected_naked_short"
    assert "SPOT_SEMANTICS_BLOCK" in [e["type"] for e in out["events"]]
    assert engine.positions == {}


def test_risk_governor_veto_is_final_and_audited(tmp_path):
    store = EventStore()
    reg = AlphaRegistry(); reg.register(validated_passport())
    engine = engine_with(store, reg, risk=RiskGovernor(max_order_notional=1.0))
    out = engine.run(signal(strength=1.0), CANDLE, equity=100_000)
    assert out["outcome"] == "risk_veto"
    types = [e["type"] for e in out["events"]]
    assert types[-1] == "RISK_DECISION" and "PAPER_ORDER" not in types
    assert engine.positions == {}


def test_active_alpha_is_determined_by_lifecycle():
    rec = AlphaRegistry().register(validated_passport())
    assert rec.is_active and rec.lifecycle == "PAPER_ACTIVE"
    # validation_status permanece campo separado (fix RC 1.0)
    assert rec.validation_status == "VALIDATED" and rec.lifecycle != rec.validation_status


def test_live_trading_remains_hard_disabled():
    store = EventStore()
    engine = engine_with(store)
    assert engine.live_trading_enabled is False
    engine.live_trading_enabled = True  # tentativa de bypass
    with pytest.raises(QuantEngineError):
        engine.run(signal(), CANDLE)
