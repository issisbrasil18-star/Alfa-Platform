"""Dashboard — renderização com backend mockado (sem HTTP real)."""
import pytest

from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@pytest.fixture
def mock_backend(monkeypatch):
    import apiclient
    data = {
        "health": {"status": "ok", "mode": "PAPER",
                   "live_trading_enabled": False,
                   "components": {"event_store": {"chain_ok": True,
                                                  "broken_seq": None,
                                                  "event_count": 6},
                                  "state_engine": {"cursor": 5,
                                                   "applied_events": 6}}},
        "state": {"cursor": 5, "state_hash": "a" * 64, "applied_events": 6,
                  "positions": {"BTCUSDT": 0.04}},
        "events": {"count": 2, "total": 6,
                   "events": [{"id": "e1", "seq": 5, "type": "PAPER_FILL",
                               "correlation_id": "corr-x",
                               "timestamp": "2026-10-01T00:00:00Z"}]},
        "run": {"outcome": "filled", "signal_generated": True,
                "correlation_id": "corr-x", "events": ["PAPER_FILL"],
                "mode": "PAPER", "live_trading_enabled": False},
        "audit": {"chain_ok": True, "broken_seq": None, "event_count": 6},
    }
    monkeypatch.setattr(apiclient, "get_health", lambda: data["health"])
    monkeypatch.setattr(apiclient, "get_state", lambda: data["state"])
    monkeypatch.setattr(apiclient, "get_events",
                        lambda limit=50: data["events"])
    monkeypatch.setattr(apiclient, "get_audit", lambda: data["audit"])
    monkeypatch.setattr(apiclient, "post_paper_run",
                        lambda symbol="BTCUSDT", interval="5m",
                        equity=10000: data["run"])
    return data


def test_home_renders_paper_badge_and_data(client, mock_backend):
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "PAPER ONLY" in html
    assert "PAPER_FILL" in html
    assert "BTCUSDT" in html


def test_backend_down_renders_error_banner(client, monkeypatch):
    import apiclient

    def boom(*args, **kw):
        raise apiclient.BackendUnavailable("connection refused")

    monkeypatch.setattr(apiclient, "get_health", boom)
    monkeypatch.setattr(apiclient, "get_state", boom)
    monkeypatch.setattr(apiclient, "get_events", boom)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Backend indisponível" in resp.get_data(as_text=True)


def test_run_cycle_flashes_outcome(client, mock_backend):
    resp = client.post("/", data={"symbol": "BTCUSDT", "equity": "10000"},
                        follow_redirects=True)
    assert resp.status_code == 200
    assert "Ciclo paper: filled (corr-x)" in resp.get_data(as_text=True)


def test_events_and_audit_pages(client, mock_backend):
    assert client.get("/events").status_code == 200
    assert client.get("/audit").status_code == 200
    assert "SIM" in client.get("/audit").get_data(as_text=True)
