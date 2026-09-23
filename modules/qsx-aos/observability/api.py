"""QSX-AOS — API read-only (PAPER_ONLY).

RC 1.7: GET /strategy/health (telemetria de estratégias)
RC 1.4: GET /events, /events/{correlation_id}, /events/verify,
        /events/export, /snapshots, /recovery/status, /replay/{correlation_id}
RC 1.5: GET /state-engine/status

No startup o stream persistido é replayado antes de a API servir estado.
Nenhuma rota cria ordem; live_trading_enabled é sempre false.
"""
import os

from fastapi import FastAPI, HTTPException, Query

from core.event_store.event_store import EventStore
from core.state_engine import StateEngine
from observability.strategy_monitor import HealthMonitor

HEALTH_TYPE = "strategy.health"


def create_app(store_path=None):
    path = store_path or os.environ.get("QSX_EVENT_STORE_PATH")
    store = EventStore(path) if path else EventStore()
    # Startup recovery: replay do stream persistido antes de servir estado
    engine = StateEngine(store, auto_recover=True)
    monitor = HealthMonitor(store)

    app = FastAPI(
        title="QSX-AOS Core",
        version="0.3.0",
        description="PAPER_ONLY / RESEARCH_ONLY. Governança, telemetria e "
                    "evidência auditável — sem execução.",
    )

    def _chain():
        ok, broken = store.verify_chain()
        return "OK" if ok else f"BROKEN seq={broken}"

    # ------------------------------------------------------------ RC 1.7
    @app.get("/strategy/health")
    def strategy_health():
        events = store.by_type(HEALTH_TYPE)
        counts = {"OK": 0, "DEGRADED": 0, "CRITICAL": 0, "INVALID": 0}
        for e in events:
            if e["payload"].get("status") in counts:
                counts[e["payload"]["status"]] += 1
        return {
            "mode": "PAPER", "live_trading_enabled": False,
            "counts": counts, "health_events": len(events),
            "total_events": len(store.events), "chain_integrity": _chain(),
            "latest": [e["payload"] for e in events[-10:]],
        }

    # ------------------------------------------------------------ RC 1.4
    @app.get("/events")
    def list_events(limit: int = Query(100, ge=1, le=1000)):
        return {
            "count": min(limit, len(store.events)),
            "total": len(store.events),
            "events": store.events[-limit:],
        }

    @app.get("/events/verify")
    def verify():
        ok, broken = store.verify_chain()
        return {"chain_ok": ok, "broken_seq": broken,
                "event_count": len(store.events)}

    @app.get("/events/export")
    def export(correlation_id: str = None):
        return store.export(correlation_id)

    @app.get("/events/{correlation_id}")
    def events_by_correlation(correlation_id: str):
        events = store.get_by_correlation(correlation_id)
        if not events:
            raise HTTPException(404, "nenhum evento com esse correlation_id")
        return {"correlation_id": correlation_id, "count": len(events),
                "events": events}

    @app.get("/snapshots")
    def snapshots():
        return {"snapshots": store.snapshots()}

    @app.get("/recovery/status")
    def recovery_status():
        ok, broken = store.verify_chain()
        return {
            "mode": "PAPER",
            "startup_replay_completed": engine.last_recovery is not None,
            "last_recovery": engine.last_recovery,
            "chain_ok": ok, "broken_seq": broken,
            "live_trading_enabled": False,
        }

    @app.get("/replay/{correlation_id}")
    def replay(correlation_id: str):
        events = store.get_by_correlation(correlation_id)
        return {"correlation_id": correlation_id, "count": len(events),
                "chain_ok": store.verify_chain()[0], "events": events}

    # ------------------------------------------------------------ RC 1.5
    @app.get("/state-engine/status")
    def state_engine_status():
        status = engine.status()
        return {
            "mode": "PAPER", "live_trading_enabled": False,
            "cursor": status["cursor"],
            "state_hash": status["state_hash"],
            "applied_events": status["applied_events"],
            "positions": status["positions"],
            "chain_integrity": _chain(),
        }

    @app.get("/")
    def root():
        return {
            "name": "QSX-AOS Core", "mode": "PAPER",
            "live_trading_enabled": False,
            "endpoints": ["/strategy/health", "/events", "/events/verify",
                          "/events/export", "/snapshots", "/recovery/status",
                          "/state-engine/status"],
        }

    app.state.store = store
    app.state.monitor = monitor
    app.state.engine = engine
    return app


app = create_app()
