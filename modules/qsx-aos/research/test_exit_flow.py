"""Saídas (sell/stop) — round-trips determinísticos no path paper."""
import pytest

from core.event_store.event_store import EventStore
from tests.test_quant_engine import engine_with, signal, validated_passport
from alpha.registry import AlphaRegistry


@pytest.fixture
def engine(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    reg = AlphaRegistry()
    reg.register(validated_passport())
    return engine_with(store, registry=reg)


def candle(closed=60000.0):
    return {"open": closed - 1, "high": closed + 1, "low": closed - 2,
            "close": closed, "volume": 10.0, "closed": True}


def test_sell_closes_entire_position(engine):
    r1 = engine.run(signal(strength=0.8), candle())
    assert r1["outcome"] == "filled"
    assert engine.positions["BTCUSDT"] > 0
    engine.run(signal(signal_id="s2", strength=0.5), candle(60100.0))
    position2 = engine.positions["BTCUSDT"]
    r3 = engine.run(signal(signal_id="s3", side="sell"), candle(59900.0))
    assert r3["outcome"] == "filled"
    assert r3["fill"]["side"] == "sell"
    # venda fechou TODA a posição (qty da proposta == posição, não strength)
    proposals = [e["payload"] for e in engine.store.by_type("PORTFOLIO_PROPOSAL")
                 if e["payload"]["side"] == "sell"]
    assert proposals[0]["qty"] == pytest.approx(position2)
    assert engine.positions["BTCUSDT"] == pytest.approx(0.0)


def test_sell_passes_risk_even_above_order_cap(engine):
    """Stop-loss nunca é vetado por teto de notional por ordem.

    Compra 2 BTC-equivalentes a 40000 (notional 80k, dentro do teto de
    100k); preço sobe para 60000 → posição vale 120k; a saída excede o
    teto por ordem e mesmo assim é aprovada (reduz exposição)."""
    r1 = engine.run(signal(strength=0.8), candle(40000.0), equity=400_000)
    assert r1["outcome"] == "filled"
    r2 = engine.run(signal(signal_id="sx", side="sell"), candle(60000.0))
    assert r2["outcome"] == "filled"
    decisions = [e["payload"] for e in engine.store.by_type("RISK_DECISION")]
    assert decisions[-1]["verdict"] == "approve"
    assert "saída" in decisions[-1]["reason"]


def test_sell_with_zero_position_is_naked_short(engine):
    r = engine.run(signal(signal_id="sz", side="sell"), candle())
    assert r["outcome"] == "rejected_naked_short"
    assert engine.positions.get("BTCUSDT", 0.0) == 0.0
