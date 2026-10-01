import pytest
from backend.services.signals.confluence import ConfluenceSignalGenerator


def make_candles(prices):
    candles = []
    for i, p in enumerate(prices):
        candles.append(
            {
                "open_time": float(1600000000000 + i * 300000),
                "open": float(p - 0.2),
                "high": float(p + 1.0),
                "low": float(p - 1.0),
                "close": float(p),
                "volume": 1000.0,
                "closed": True,
            }
        )
    return candles


def test_signal_short_series_returns_none():
    prices = [100.0 + i for i in range(20)]
    candles = make_candles(prices)

    generator = ConfluenceSignalGenerator(symbol="BTCUSDT")
    sig = generator.build(candles)

    assert sig is None
    assert generator.last_reason is not None
    assert "Insufficient candles" in generator.last_reason


def test_signal_ranging_returns_none():
    prices = [100.0 + (1.0 if i % 2 == 0 else -1.0) for i in range(40)]
    candles = make_candles(prices)

    generator = ConfluenceSignalGenerator(symbol="BTCUSDT")
    sig = generator.build(candles)

    assert sig is None
    assert generator.last_reason is not None


def test_signal_trending_returns_buy_signal():
    prices = []
    p = 100.0
    for i in range(25):
        p += 2.0
        prices.append(p)
    for i in range(20):
        if i % 2 == 0:
            p -= 1.0
        else:
            p += 1.0
        prices.append(p)

    candles = make_candles(prices)

    generator = ConfluenceSignalGenerator(symbol="BTCUSDT")
    sig = generator.build(candles)

    assert sig is not None
    assert sig["alpha_id"] == "tribot.confluence.v1"
    assert isinstance(sig["signal_id"], str)
    assert len(sig["signal_id"]) == 64
    assert sig["instrument"] == "BTCUSDT"
    assert sig["side"] == "buy"
    assert 0.0 <= sig["strength"] <= 1.0
    assert sig["qty"] == 0.0
    assert generator.last_reason is None


def test_signal_determinism():
    prices = []
    p = 100.0
    for i in range(25):
        p += 2.0
        prices.append(p)
    for i in range(20):
        if i % 2 == 0:
            p -= 1.0
        else:
            p += 1.0
        prices.append(p)

    candles = make_candles(prices)

    generator1 = ConfluenceSignalGenerator(symbol="ETHUSDT")
    generator2 = ConfluenceSignalGenerator(symbol="ETHUSDT")

    sig1 = generator1.build(candles)
    sig2 = generator2.build(candles)

    assert sig1 == sig2
    assert sig1["instrument"] == "ETHUSDT"
