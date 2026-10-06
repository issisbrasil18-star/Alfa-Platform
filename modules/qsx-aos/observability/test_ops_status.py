"""P0-07 — ops_status: todo evento crítico aparece como ALERTA."""
import pytest

from core.event_store.event_store import EventStore
from observability.ops_status import snapshot


class FakeKillSwitch:
    def __init__(self, engaged=False, reason=None):
        self._engaged = engaged
        self._reason = reason

    def engaged(self):
        return self._engaged

    def reason(self):
        return self._reason


class FakeMarket:
    def __init__(self, age_seconds=10.0, empty=False):
        import time
        self._cache = {} if empty else {
            ("BTCUSDT", "5m", 100): (time.time() - age_seconds,
                                     [{"open_time": 1.0, "close": 100.0}])}


REQUIRED_TOP = ("mode", "live_trading_enabled", "uptime_seconds", "health",
                "kill_switch", "market", "orders", "positions", "exposure",
                "reconciliation", "alerts")


def test_snapshot_has_every_field(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    snap = snapshot(store, positions={"BTCUSDT": 0.5},
                    market=FakeMarket(), mode="PAPER")
    for key in REQUIRED_TOP:
        assert key in snap, f"campo faltando: {key}"
    for key in ("chain_ok", "broken_seq", "event_count"):
        assert key in snap["health"]
    for key in ("engaged", "reason"):
        assert key in snap["kill_switch"]
    for key in ("source", "stale", "age_seconds"):
        assert key in snap["market"]
    assert snap["exposure"]["open_symbols"] == ["BTCUSDT"]
    assert snap["alerts"] == []  # tudo sadio: zero alertas, zero silêncio


def test_kill_switch_engaged_is_alert(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    ks = FakeKillSwitch(engaged=True, reason="manual test")
    snap = snapshot(store, kill_switch=ks)
    codes = [a["code"] for a in snap["alerts"]]
    assert "KILL_SWITCH_ACTIVE" in codes
    assert snap["kill_switch"] == {"engaged": True, "reason": "manual test"}


def test_stale_market_is_alert(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    snap = snapshot(store, market=FakeMarket(age_seconds=9999.0))
    codes = [a["code"] for a in snap["alerts"]]
    assert "MARKET_STALE" in codes
    snap = snapshot(store, market=FakeMarket(empty=True))
    codes = [a["code"] for a in snap["alerts"]]
    assert "MARKET_NO_DATA" in codes


def test_reconciliation_mismatch_is_alert(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    store.append("LIVE_RECONCILIATION", {
        "client_order_id": "ALFA-1", "local_status": "NEW",
        "remote_status": "REJECTED", "mismatch": True})
    snap = snapshot(store)
    codes = [a["code"] for a in snap["alerts"]]
    assert "RECONCILIATION_MISMATCH" in codes
    assert snap["reconciliation"]["last_remote_status"] == "REJECTED"


def test_orphan_order_is_alert(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    store.append("LIVE_ORPHAN_ORDER_DETECTED", {"client_order_id": "X"})
    snap = snapshot(store)
    codes = [a["code"] for a in snap["alerts"]]
    assert "ORPHAN_ORDER_DETECTED" in codes


def test_order_counters_from_store(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    store.append("PAPER_FILL", {"side": "buy", "qty": 1, "price": 100,
                                "instrument": "BTCUSDT"})
    store.append("LIVE_AUTH_REJECTED", {"reason": "token ausente"})
    snap = snapshot(store)
    assert snap["orders"]["paper_fills"] == 1
    assert snap["orders"]["live_auth_rejected"] == 1
    assert snap["health"]["event_count"] == 2


# ------------------------- P0-10: AUDIT_ALERT vira alerta no /v1/ops
def test_audit_alert_surfaced(tmp_path):
    store = EventStore(str(tmp_path / "s.db"))
    store.append("PAPER_SIGNAL", {"action": "buy"})  # lineage ausente
    from observability.audit_check import AuditCheck
    report = AuditCheck(store).run()
    assert report["verdict"] == "FAIL"
    snap = snapshot(store)
    codes = [a["code"] for a in snap["alerts"]]
    assert "AUDIT_FAILURE" in codes
    assert snap["audit"]["last_alert"] is True
    assert snap["audit"]["findings_count"] >= 1
