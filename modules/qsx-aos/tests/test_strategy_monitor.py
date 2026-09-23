"""Gate STRATEGY-01 — TEST + FAILURE TEST (StrategyMonitor/HealthMonitor)."""
from datetime import datetime, timedelta, timezone

import pytest

from core.event_store.event_store import EventStore
from observability.strategy_monitor import (
    HealthMonitor, StrategyMonitor, StrategySignal)

NOW = datetime(2026, 9, 21, 12, 0, 0, tzinfo=timezone.utc)


def sig(latency_ms=None, **kw):
    base = dict(
        strategy_id="tribot.trend_hunter", alpha_id="a1", signal_id="s1",
        model_id="m1", direction="long", confidence=0.8, score=0.6,
        source_timestamp=NOW - timedelta(milliseconds=latency_ms or 50),
    )
    base.update(kw)
    return StrategySignal(**base)


# ---------------------------------------------------------------- TEST
def test_latency_under_100ms_is_ok():
    e = StrategyMonitor().evaluate(sig(50), NOW)
    assert e.status == "OK"
    assert 49 <= e.latency_ms <= 51


def test_latency_100_499ms_is_degraded():
    assert StrategyMonitor().evaluate(sig(250), NOW).status == "DEGRADED"


def test_latency_above_500ms_is_critical():
    assert StrategyMonitor().evaluate(sig(600), NOW).status == "CRITICAL"


def test_event_carries_all_contract_fields():
    e = StrategyMonitor().evaluate(sig(50), NOW)
    for field in ("event_id", "source_timestamp", "received_timestamp",
                  "strategy_id", "alpha_id", "signal_id", "model_id",
                  "direction", "confidence", "status", "latency_ms",
                  "score", "reason_codes"):
        assert hasattr(e, field)


# -------------------------------------------------------- FAILURE TEST
def test_future_source_timestamp_is_invalid():
    e = StrategyMonitor().evaluate(sig(50, source_timestamp=NOW + timedelta(seconds=10)), NOW)
    assert e.status == "INVALID"
    assert "FUTURE_SOURCE_TIMESTAMP" in e.reason_codes


def test_invalid_source_timestamp_is_invalid():
    e = StrategyMonitor().evaluate(sig(source_timestamp="não é datetime"), NOW)
    assert e.status == "INVALID"
    assert "INVALID_SOURCE_TIMESTAMP" in e.reason_codes


def test_naive_timestamp_is_invalid():
    e = StrategyMonitor().evaluate(sig(source_timestamp=NOW.replace(tzinfo=None)), NOW)
    assert e.status == "INVALID"


@pytest.mark.parametrize("attr", ["strategy_id", "alpha_id", "signal_id", "model_id"])
def test_missing_strategy_identity_is_invalid(attr):
    e = StrategyMonitor().evaluate(sig(**{attr: ""}), NOW)
    assert e.status == "INVALID"


def test_invalid_direction_is_invalid():
    assert StrategyMonitor().evaluate(sig(direction="buy"), NOW).status == "INVALID"


@pytest.mark.parametrize("value", [-0.1, 1.5, None])
def test_invalid_confidence_is_invalid(value):
    assert StrategyMonitor().evaluate(sig(confidence=value), NOW).status == "INVALID"


@pytest.mark.parametrize("value", [-0.5, 2.0, None])
def test_invalid_score_is_invalid(value):
    assert StrategyMonitor().evaluate(sig(score=value), NOW).status == "INVALID"


# ---------------------------------------------------- idempotência
def test_duplicate_telemetry_creates_no_second_event():
    store = EventStore()
    hm = HealthMonitor(store)
    s = sig(50)
    e1, c1 = hm.ingest(StrategyMonitor().evaluate(s, NOW))
    e2, c2 = hm.ingest(StrategyMonitor().evaluate(s, NOW))
    assert c1 and not c2
    assert len(store.events) == 1
    assert e2["event_id"] == e1["event_id"]


def test_idempotency_key_is_deterministic():
    a, b = sig(50), sig(50)
    assert a.idempotency_key() == b.idempotency_key()
    assert a.idempotency_key() != sig(250, signal_id="s2").idempotency_key()
