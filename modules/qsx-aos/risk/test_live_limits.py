"""Gate 3 — hard limits live: veto, caps e fail-closed."""
import pytest

from risk.live_limits import LiveRiskLimits, RiskLimitVeto

L = dict(max_order_notional=100, max_position_notional=300,
         max_global_notional=500, daily_loss_limit_pct=2.0,
         max_orders_per_minute=2)


def order(notional=50.0):
    return {"symbol": "BTCUSDT", "side": "BUY", "qty": notional / 50000.0,
            "price": 50000.0, "type": "LIMIT"}


def test_ok_order_passes():
    l = LiveRiskLimits(**L)
    assert l.check(order(), 0.0, 0.0, 10000.0, 0.0, 1_000_000)


def test_order_cap_vetoes():
    l = LiveRiskLimits(**L)
    with pytest.raises(RiskLimitVeto):
        l.check(order(notional=150.0), 0.0, 0.0, 10000.0, 0.0, 1)


def test_position_and_global_caps():
    l = LiveRiskLimits(**L)
    with pytest.raises(RiskLimitVeto):  # 250 + 60 > 300
        l.check(order(60), 250.0, 0.0, 10000.0, 0.0, 1)
    with pytest.raises(RiskLimitVeto):  # 460 + 60 > 500
        l.check(order(60), 100.0, 460.0, 10000.0, 0.0, 1)


def test_daily_loss_stop():
    l = LiveRiskLimits(**L)
    with pytest.raises(RiskLimitVeto):  # -250 <= -2% de 10000
        l.check(order(), 0.0, 0.0, 10000.0, -250.0, 1)


def test_rate_limit():
    l = LiveRiskLimits(**L)
    t = 1_000_000
    assert l.check(order(), 0, 0, 10000.0, 0.0, t)
    assert l.check(order(), 0, 0, 10000.0, 0.0, t + 1000)
    with pytest.raises(RiskLimitVeto):
        l.check(order(), 0, 0, 10000.0, 0.0, t + 2000)
    # janela de 1 min passou: libera de novo
    assert l.check(order(), 0, 0, 10000.0, 0.0, t + 61_000)


def test_missing_data_fail_closed():
    l = LiveRiskLimits(**L)
    with pytest.raises(RiskLimitVeto):
        l.check(order(), None, 0.0, 10000.0, 0.0, 1)
    with pytest.raises(RiskLimitVeto):
        l.check(order(), 0.0, 0.0, 10000.0, None, 1)
