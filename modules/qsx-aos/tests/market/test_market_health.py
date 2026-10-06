"""RC 1.6 MARKET — TickMonitor, OrderBookMonitor e persistência auditável."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from core.event_store.event_store import EventStore
from market.tick_monitor import TickMonitor
from market.order_book_monitor import OrderBookMonitor
from observability.health_monitor import HealthMonitor


def t(ms):
    src = datetime(2026, 9, 6, 12, 0, tzinfo=timezone.utc)
    return src.isoformat(), (src + timedelta(milliseconds=ms)).isoformat()


def book(ms=50, bids=None, asks=None, depth=None):
    s, r = t(ms)
    return OrderBookMonitor().evaluate('BTCUSDT', s, r,
                                      bids if bids is not None else [(100, 5), (99, 5)],
                                      asks if asks is not None else [(101, 4), (102, 6)],
                                      depth if depth is not None else 4)


# ------------------------------------------------------------- TickMonitor
def test_tick_ok_50ms():
    assert TickMonitor().evaluate('BTCUSDT', *t(50)).status == 'OK'


def test_tick_degraded_150ms():
    e = TickMonitor().evaluate('BTCUSDT', *t(150))
    assert e.status == 'DEGRADED' and 'LATENCY_DEGRADED' in e.anomaly_codes


def test_tick_critical_500ms():
    e = TickMonitor().evaluate('BTCUSDT', *t(500))
    assert e.status == 'CRITICAL' and 'LATENCY_CRITICAL' in e.anomaly_codes


def test_tick_invalid_and_future_timestamps():
    assert TickMonitor().evaluate('BTCUSDT', 'bad', 'bad').status == 'INVALID'
    e = TickMonitor().evaluate('BTCUSDT', *t(-1))
    assert e.status == 'INVALID' and 'FUTURE_TIMESTAMP' in e.anomaly_codes


# --------------------------------------------------------- OrderBookMonitor
def test_book_ok():
    assert book().status == 'OK'


def test_book_degraded_latency():
    assert book(150).status == 'DEGRADED'


def test_book_empty_book():
    assert 'EMPTY_BOOK' in book(bids=[], asks=[], depth=0).anomaly_codes


def test_book_invalid_spread():
    e = book(bids=[(101, 1)], asks=[(100, 1)], depth=2)
    assert 'INVALID_SPREAD' in e.anomaly_codes


def test_book_depth_inconsistent():
    assert 'DEPTH_INCONSISTENT' in book(depth=99).anomaly_codes


def test_book_stale():
    assert 'STALE_BOOK' in book(10_000).anomaly_codes


def test_book_fields_complete():
    e = book().to_dict()
    for k in ('event_id', 'source_timestamp', 'received_timestamp',
              'latency_ms', 'symbol', 'depth', 'bid_ask_imbalance',
              'spread', 'bids', 'asks', 'anomaly_codes'):
        assert k in e


# ------------------------------------------- persistência (idempotência G4)
def _health_event(ms=50):
    return TickMonitor().evaluate('BTCUSDT', *t(ms))


def test_duplicate_health_event_does_not_duplicate_telemetry(tmp_path):
    store = EventStore(str(tmp_path / 'e.db'))
    hm = HealthMonitor(store)
    a, created_a = hm.record(_health_event())
    b, created_b = hm.record(_health_event())  # mesmo conteúdo
    assert created_a is True and created_b is False
    assert a['event_id'] == b['event_id']
    assert len(store.events) == 1
    ok, broken = store.verify_chain()
    assert ok is True


def test_health_events_persist_and_recover(tmp_path):
    p = str(tmp_path / 'e.db')
    store = EventStore(p)
    HealthMonitor(store).record(_health_event())
    store.close()
    restored = EventStore(p)
    events = [e for e in restored.events if e['type'] == 'MARKET_HEALTH_CHECK']
    assert len(events) == 1
    ok, _ = restored.verify_chain()
    assert ok is True
    restored.close()


def test_integrity_detects_corruption(tmp_path):
    p = str(tmp_path / 'e.db')
    store = EventStore(p)
    HealthMonitor(store).record(_health_event())
    store.close()
    conn = sqlite3.connect(p)
    conn.execute("UPDATE events SET payload='{}' WHERE seq=0")
    conn.commit(); conn.close()
    from core.event_store.event_store import EventStoreError
    with pytest.raises(EventStoreError):
        EventStore(p)  # fail-closed: nem abre com telemetria adulterada


def test_idempotency_key_deterministic():
    a = _health_event()
    b = _health_event()
    assert a.idempotency_key() == b.idempotency_key()
    assert a.idempotency_key() != _health_event(60).idempotency_key()
