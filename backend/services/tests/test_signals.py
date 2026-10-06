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


# ------------------------------------------------------------- exits (round-trips)
def uptrend_prices(n=40, base=100.0):
    return [base + 2.0 * i for i in range(n)]


def test_exit_stop_loss():
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    # subiu até 178, caiu para 174.0 (vwap 177 → -1.7%... usar queda de 3%)
    prices = uptrend_prices(38, 100.0) + [177.0, 171.0]
    candles = make_candles(prices)
    sig = gen.build_exit(candles, position_qty=0.5, entry_vwap=177.0)
    assert sig is not None and sig["side"] == "sell"
    assert "stop_loss" in sig["exit_reason"]
    assert sig["alpha_id"] == "tribot.confluence.v1"


def test_exit_take_profit():
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    prices = uptrend_prices(38, 100.0) + [177.0, 185.5]  # +4.8% sobre 177
    candles = make_candles(prices)
    sig = gen.build_exit(candles, position_qty=0.5, entry_vwap=177.0)
    assert sig is not None and "take_profit" in sig["exit_reason"]


def test_exit_trend_break_when_no_stop_or_tp():
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    # flat/ranging: sem stop nem take, mas regime deixa de ser trending_up
    prices = [100.0 + (1.0 if i % 2 == 0 else -1.0) for i in range(40)]
    candles = make_candles(prices)
    sig = gen.build_exit(candles, position_qty=0.5, entry_vwap=100.5)
    assert sig is not None and "trend_exit" in sig["exit_reason"]


def test_exit_hold_when_uptrend_intact():
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    prices = uptrend_prices(40, 100.0)  # alta contínua, sem stop nem take
    candles = make_candles(prices)
    # último close 178; vwap 173 → nem -2% (169.5) nem +4% (179.9)
    sig = gen.build_exit(candles, position_qty=0.5, entry_vwap=173.0)
    assert sig is None
    assert "hold" in gen.last_reason


def test_exit_requires_position():
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    candles = make_candles(uptrend_prices(40, 100.0))
    assert gen.build_exit(candles, position_qty=0.0, entry_vwap=100.0) is None
    assert gen.build_exit(candles, position_qty=None, entry_vwap=None) is None


def test_exit_without_vwap_falls_back_to_trend_only():
    """Sem VWAP não há stop/take (fail-closed) — só quebra de tendência."""
    gen = ConfluenceSignalGenerator(symbol="BTCUSDT")
    # queda de 10% mas sem vwap: stop não pode avaliar; tendência ainda up?
    prices = [100.0 + 2.0 * i for i in range(39)] + [95.0]
    candles = make_candles(prices)
    sig = gen.build_exit(candles, position_qty=0.5, entry_vwap=None)
    # quebrou EMA21/regime → trend_exit é a válvula
    assert sig is not None and "trend_exit" in sig["exit_reason"]


def test_exit_signal_id_is_deterministic():
    gen1 = ConfluenceSignalGenerator(symbol="BTCUSDT")
    gen2 = ConfluenceSignalGenerator(symbol="BTCUSDT")
    candles = make_candles([100.0 + 2.0 * i for i in range(38)] + [177.0, 171.0])
    a = gen1.build_exit(candles, 0.5, 177.0)
    b = gen2.build_exit(candles, 0.5, 177.0)
    assert a["signal_id"] == b["signal_id"]


# ----------------------------- P0-03: MAX_HOLDING_TIME + reason canônico
def _uptrend():
    """40 candles subindo: regime trending_up, tese intacta."""
    return make_candles([100.0 + 1.5 * i for i in range(40)])


def test_exit_max_holding_time():
    gen = ConfluenceSignalGenerator(max_holding_time_ms=3600_000)
    candles = _uptrend()
    # tese intacta (sem stop/take/tendência), mas posição velha de 2h
    sig = gen.build_exit(candles, 0.5, candles[-1]["close"] * 1.0,
                        entry_ts_ms=1000.0, now_ts_ms=1000.0 + 2 * 3600_000)
    assert sig is not None and sig["side"] == "sell"
    assert sig["exit_reason_code"] == "MAX_HOLDING_TIME"
    assert "max_holding" in sig["exit_reason"]
    assert sig["exit_state"] == "EXIT_TRIGGERED"


def test_exit_max_holding_disabled_by_none():
    gen = ConfluenceSignalGenerator(max_holding_time_ms=None)
    candles = _uptrend()
    sig = gen.build_exit(candles, 0.5, candles[-1]["close"],
                         entry_ts_ms=1000.0, now_ts_ms=1000.0 + 999 * 3600_000)
    assert sig is None  # sem tese quebrada e sem limite: hold


def test_exit_reason_code_canonical_enum():
    gen = ConfluenceSignalGenerator()
    candles = _uptrend()
    last = candles[-1]["close"]
    # stop_loss: preço 5% abaixo do vwap de entrada
    sig = gen.build_exit(candles, 0.5, last * 1.05)
    assert sig["exit_reason_code"] == "STOP_LOSS"
    assert sig["exit_state"] == "EXIT_TRIGGERED"
    # take_profit: preço 4% acima do vwap
    sig = gen.build_exit(candles, 0.5, last * 0.96)
    assert sig["exit_reason_code"] == "TAKE_PROFIT"
    # invalidation: vwap neutro mas tendência quebrada (velas em queda)
    falling = make_candles([200.0 - 2.0 * i for i in range(40)])
    sig = gen.build_exit(falling, 0.5, falling[-1]["close"])
    assert sig is not None
    assert sig["exit_reason_code"] == "INVALIDATION"
