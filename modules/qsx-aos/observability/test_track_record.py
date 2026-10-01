"""Gate 1 — track record: métricas honestas e pendências explícitas."""
import pytest

from core.event_store.event_store import EventStore
from observability.track_record import TrackRecord


def seed_fills(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "buy",
                                "qty": 0.001, "price": 50000.0,
                                "fees": 0.05, "latency_ms": 3,
                                "status": "filled", "maker": True},
                 correlation_id="c1")
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "buy",
                                "qty": 0.001, "price": 52000.0,
                                "fees": 0.052, "latency_ms": 3,
                                "status": "filled", "maker": True},
                 correlation_id="c2")
    return store


def test_report_counts_fills_fees_and_chain(tmp_path):
    r = TrackRecord(seed_fills(tmp_path)).report()
    assert r["activity"]["fills"] == 2
    assert r["economics"]["total_fees"] == pytest.approx(0.102)
    assert r["chain"]["integrity_ok"] is True
    assert r["positions"]["BTCUSDT"]["qty"] == pytest.approx(0.002)


def test_unrealized_with_marks(tmp_path):
    r = TrackRecord(seed_fills(tmp_path), marks={"BTCUSDT": 60000}).report()
    # custo 50 + 52 = 102; valor 0.002*60000 = 120
    assert r["economics"]["unrealized_pnl"] == pytest.approx(18.0)


def test_pending_is_explicit_until_gate1(tmp_path):
    r = TrackRecord(seed_fills(tmp_path)).with_pending()
    assert r["gate1_passed"] is False
    assert any("90 dias" in p for p in r["pending_metrics"])
    assert any("round-trips" in p for p in r["pending_metrics"])


def test_round_trip_enables_realized_tracking(tmp_path):
    store = seed_fills(tmp_path)
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "sell",
                                "qty": 0.001, "price": 56000.0, "fees": 0.056,
                                "status": "filled"}, correlation_id="c3")
    r = TrackRecord(store).report()
    assert r["positions"]["BTCUSDT"]["sells"] == 1
    assert r["positions"]["BTCUSDT"]["qty"] == pytest.approx(0.001)


def test_empty_store_is_valid_and_pending(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    r = TrackRecord(store).with_pending()
    assert r["activity"]["fills"] == 0 and r["gate1_passed"] is False
