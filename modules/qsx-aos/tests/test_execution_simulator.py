"""RC 0.10/1.0 — microstructure simulator: livro L2, partial fills,
maker/taker, latência determinística única, market impact."""
from execution.paper.simulator import ExecutionSimulator, L2OrderBook

CANDLE = {"high": 61000, "low": 59000, "close": 60000, "volume": 500, "closed": True}


def test_book_seeding_deterministic():
    b1, b2 = L2OrderBook.from_candle(CANDLE), L2OrderBook.from_candle(CANDLE)
    assert b1.bids == b2.bids and b1.asks == b2.asks
    assert len(b1.bids) == 10 and len(b1.asks) == 10
    assert all(p < 60000 for p, _ in b1.bids)
    assert all(p > 60000 for p, _ in b1.asks)


def test_market_order_fills_against_asks():
    r = ExecutionSimulator().execute(
        {"instrument": "BTCUSDT", "side": "buy", "qty": 3.0, "type": "market"}, CANDLE)
    assert r.status == "filled" and r.filled_qty == 3.0
    assert r.avg_price > 60000  # consome asks acima do close
    assert r.maker is False
    assert r.fees > 0


def test_oversized_order_partial_fill():
    r = ExecutionSimulator().execute(
        {"instrument": "BTCUSDT", "side": "buy", "qty": 9999.0, "type": "market"}, CANDLE)
    assert r.status == "partial"
    assert r.filled_qty == 500.0     # toda a liquidez do livro
    assert r.remaining_qty == 9999.0 - 500.0


def test_one_deterministic_latency_sample_per_order():
    sim = ExecutionSimulator()
    o = {"instrument": "BTCUSDT", "side": "buy", "qty": 1.0, "type": "market"}
    assert sim.execute(o, CANDLE).latency_ms == sim.execute(o, CANDLE).latency_ms
    other = dict(o, qty=2.0)
    assert sim.execute(o, CANDLE).latency_ms == sim.execute(o, CANDLE).latency_ms  # idempotente
    lat = sim.execute(o, CANDLE).latency_ms
    assert 50 <= lat <= 499


def test_market_impact_grows_with_size():
    sim = ExecutionSimulator()
    small = sim.execute({"instrument": "X", "side": "buy", "qty": 0.01, "type": "market"}, CANDLE)
    big = sim.execute({"instrument": "X", "side": "buy", "qty": 400.0, "type": "market"}, CANDLE)
    assert big.impact_bps > small.impact_bps
    assert small.impact_bps >= 0


def test_limit_maker_fee_applies():
    sim = ExecutionSimulator(maker_fee=0.0005, taker_fee=0.001)
    r = sim.execute({"instrument": "BTCUSDT", "side": "buy", "qty": 1.0,
                     "type": "limit", "limit_price": 60500.0}, CANDLE)
    assert r.maker is True
    assert r.avg_price <= 60500


def test_zero_qty_rejected():
    r = ExecutionSimulator().execute(
        {"instrument": "X", "side": "buy", "qty": 0.0, "type": "market"}, CANDLE)
    assert r.status == "rejected" and r.filled_qty == 0.0


def test_simulator_never_touches_exchange():
    import execution.paper.simulator as m
    src = open(m.__file__).read()
    for banned in ("requests", "ccxt", "websocket", "aiohttp"):
        assert banned not in src
