"""Gate STRATEGY-01 — API read-only (PAPER_ONLY)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from observability.api import create_app

NOW = datetime(2026, 9, 21, 12, 0, 0, tzinfo=timezone.utc)


def _client(tmp_path):
    app = create_app(store_path=str(tmp_path / "events.jsonl"))
    return TestClient(app), app


def test_health_endpoint_is_read_only_paper(tmp_path):
    client, app = _client(tmp_path)
    r = client.get("/strategy/health")
    assert r.status_code == 200
    body = r.json()
    assert body["live_trading_enabled"] is False
    assert body["mode"] == "PAPER"
    assert body["chain_integrity"] == "OK"
    # read-only: chamar de novo não muda nada
    assert client.get("/strategy/health").json() == body


def test_health_counts_after_telemetry(tmp_path):
    client, app = _client(tmp_path)
    from observability.strategy_monitor import StrategyMonitor, StrategySignal
    m = StrategyMonitor()
    app.state.monitor.ingest(m.evaluate(StrategySignal(
        strategy_id="t", alpha_id="a", signal_id="s", model_id="m",
        direction="long", confidence=0.5, score=0.5,
        source_timestamp=NOW - timedelta(milliseconds=50)), NOW))
    body = client.get("/strategy/health").json()
    assert body["counts"]["OK"] == 1
    assert body["health_events"] == 1


def test_endpoint_never_creates_orders(tmp_path):
    client, _ = _client(tmp_path)
    assert client.post("/strategy/health").status_code == 405
    assert client.get("/strategy/health").json()["live_trading_enabled"] is False


# ------------------------------------------------ RC 1.4 / RC 1.5 endpoints
def test_events_and_verify_endpoints(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"))
    client = TestClient(app)
    app.state.store.append(
        "PAPER_FILL",
        {"instrument": "BTCUSDT", "side": "buy", "qty": 0.5, "price": 60000},
        correlation_id="corr-9")
    assert client.get("/events").json()["total"] == 1
    body = client.get("/events/corr-9").json()
    assert body["count"] == 1
    assert client.get("/events/verify").json()["chain_ok"] is True
    assert client.get("/replay/corr-9").json()["count"] == 1
    assert client.get("/events/verify").json()["event_count"] == 1


def test_missing_correlation_returns_404(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"))
    client = TestClient(app)
    assert client.get("/events/nao-existe").status_code == 404


def test_state_engine_status_and_recovery(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"))
    client = TestClient(app)
    app.state.store.append(
        "PAPER_FILL",
        {"instrument": "ETHUSDT", "side": "buy", "qty": 2.0, "price": 3000})
    app.state.engine.project()  # evento chegou depois do startup replay
    body = client.get("/state-engine/status").json()
    assert body["cursor"] == 0
    assert len(body["state_hash"]) == 64
    assert body["live_trading_enabled"] is False
    rec = client.get("/recovery/status").json()
    assert rec["startup_replay_completed"] is True
    assert rec["live_trading_enabled"] is False


def test_snapshots_endpoint(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"))
    client = TestClient(app)
    app.state.store.append("PAPER_FILL", {"instrument": "BTC", "side": "buy", "qty": 1, "price": 1})
    app.state.engine.project()
    app.state.engine.checkpoint()
    snaps = client.get("/snapshots").json()["snapshots"]
    assert len(snaps) == 1 and snaps[0]["cursor_seq"] == 0


def test_root_declares_paper_only(tmp_path):
    app = create_app(store_path=str(tmp_path / "e.db"))
    body = TestClient(app).get("/").json()
    assert body["live_trading_enabled"] is False
    assert body["mode"] == "PAPER"
