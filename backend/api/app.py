"""Alfa-Platform API v1 — orquestração fina do pipeline paper.

Toda autoridade (risco, execução, governança) vive em modules/qsx-aos.
Esta API apenas orquestra: dados de mercado públicos -> sinal ->
QuantEngine governado -> EventStore/StateEngine. PAPER_ONLY: não existe
rota de ordem real, cliente de exchange nem credencial nesta camada.
"""
import os

import backend.bootstrap as bootstrap  # noqa: F401 — sys.path do core
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from alpha.registry import AlphaRegistry
from backend.api.governance_seed import ALPHA_ID, make_validated_passport
from backend.services.market import MarketDataError, market_service_from_env
from backend.services.market.binance_public import MarketDataService
from backend.services.signals.confluence import ConfluenceSignalGenerator
from core.event_store.event_store import EventStore
from core.state_engine import StateEngine
from research.quant_engine import QuantEngine

VERSION = "1.0.0"
DEFAULT_STORE = os.environ.get("ALFA_EVENT_STORE_PATH", "alfa_events.db")


def create_app(store_path=None, market=None, generator=None):
    store = EventStore(store_path or DEFAULT_STORE)
    engine_state = StateEngine(store, auto_recover=True)
    registry = AlphaRegistry()
    registry.register(make_validated_passport())
    quant = QuantEngine(store, registry=registry)
    market = market or market_service_from_env()
    generator = generator or ConfluenceSignalGenerator()
    import time as _time
    _process_started_ms = _time.time() * 1000.0

    app = FastAPI(
        title="Alfa-Platform API", version=VERSION,
        description="Pipeline paper governado (PAPER_ONLY). Sem execução real.",
    )

    def _paper_meta():
        ok, broken = store.verify_chain()
        return {"mode": "PAPER", "live_trading_enabled": False,
                "chain_ok": ok, "broken_seq": broken}

    def _project_state():
        engine_state.project()

    @app.get("/")
    def root():
        return {"name": "Alfa-Platform API", "version": VERSION,
                "mode": "PAPER", "live_trading_enabled": False,
                "endpoints": ["/v1/health", "/v1/paper/run", "/v1/state",
                              "/v1/events", "/v1/audit/verify"]}

    @app.get("/v1/health")
    def health():
        ok, broken = store.verify_chain()
        _project_state()
        status = engine_state.status()
        return {"status": "ok", "mode": "PAPER",
                "live_trading_enabled": False,
                "components": {
                    "event_store": {"chain_ok": ok, "broken_seq": broken,
                                    "event_count": len(store.events)},
                    "state_engine": {"cursor": status["cursor"],
                                     "applied_events": status["applied_events"]}}}

    def _entry_vwap(symbol):
        """VWAP de entrada derivado dos PAPER_FILLs do EventStore
        (determinístico, replayable; o core continua a autoridade)."""
        qty = cost = 0.0
        for e in store.events:
            if e["type"] != "PAPER_FILL":
                continue
            p = e["payload"] or {}
            if p.get("instrument") != symbol or not p.get("qty"):
                continue
            q, pr = float(p["qty"]), float(p["price"])
            if p.get("side") == "buy":
                qty += q
                cost += q * pr
            else:
                qty -= q
                cost -= q * pr
        return cost / qty if qty > 1e-12 else None

    def _entry_info(symbol):
        """(vwap, ts_ms) de entrada derivados dos PAPER_FILLs do
        EventStore — determinístico, replayable."""
        qty = cost = 0.0
        ts_ms = None
        for e in store.events:
            if e["type"] != "PAPER_FILL":
                continue
            p = e["payload"] or {}
            if p.get("instrument") != symbol or not p.get("qty"):
                continue
            q, pr = float(p["qty"]), float(p["price"])
            if p.get("side") == "buy":
                qty += q
                cost += q * pr
                ts_ms = e["ts"]
            else:
                qty -= q
                cost -= q * pr
        if qty <= 1e-12:
            return None, None
        from datetime import datetime
        try:
            ms = datetime.fromisoformat(ts_ms.replace("Z", "+00:00")).timestamp() * 1000
        except Exception:
            ms = None
        return cost / qty, ms

    def _exit_engine():
        from core.exit_engine import ExitEngine
        eng = ExitEngine()
        # reconstrói o estado do ciclo a partir das posições projetadas
        for sym, pos in engine_state.state["positions"].items():
            if float(pos) > 1e-12:
                eng.set_state(sym, "OPEN")
        return eng

    @app.post("/v1/paper/run")
    def paper_run(symbol: str = "BTCUSDT", interval: str = "5m",
                  equity: float = 10000.0):
        try:
            candles = market.fetch_candles(symbol=symbol, interval=interval)
        except MarketDataError as exc:
            return JSONResponse(status_code=503,
                                content={"detail": f"market data: {exc}"})
        generator.symbol = symbol
        _project_state()
        positions = engine_state.state["positions"]
        position = float(positions.get(symbol, 0.0))
        # State Engine é a autoridade de estado: sincroniza o cache do engine
        quant.positions = {k: float(v) for k, v in positions.items()}

        signal = None
        entry_vwap, entry_ts_ms = (None, None)
        if position > 1e-12:
            # com posição aberta: só saída (round-trip limpo, sem piramidação)
            entry_vwap, entry_ts_ms = _entry_info(symbol)
            from datetime import datetime, timezone
            now_ms = datetime.now(timezone.utc).timestamp() * 1000
            signal = generator.build_exit(candles, position, entry_vwap,
                                           entry_ts_ms=entry_ts_ms,
                                           now_ts_ms=now_ms)
            if signal is None:
                return {"outcome": "hold", "signal_generated": False,
                        "reason": generator.last_reason, "symbol": symbol,
                        "position": position, "entry_vwap": entry_vwap,
                        "exit_state": "OPEN",
                        "candles": len(candles), **_paper_meta()}
        else:
            signal = generator.build(candles)
        if signal is None:
            return {"outcome": "no_signal", "signal_generated": False,
                    "reason": generator.last_reason, "symbol": symbol,
                    "candles": len(candles), **_paper_meta()}

        candle = candles[-1]
        corr = quant.correlation_id(signal["alpha_id"], signal["signal_id"], candle)
        if store.get_by_correlation(corr):
            return {"outcome": "already_processed", "signal_generated": True,
                    "correlation_id": corr, **_paper_meta()}

        # P0-03: transições válidas pela máquina de estados formal
        from core.exit_engine import ExitEngineError
        eng = _exit_engine()
        is_exit = bool(signal.get("exit_reason"))
        try:
            if is_exit:
                eng.transition(symbol, "EXIT_TRIGGERED",
                                exit_reason=signal["exit_reason"])
            else:
                eng.transition(symbol, "ENTRY_PENDING")
        except ExitEngineError as exc:
            return JSONResponse(status_code=409,
                                content={"detail": f"exit engine: {exc}"})

        result = quant.run(signal, candle, equity=equity)
        _project_state()
        if signal.get("exit_reason"):
            result = {**result, "exit_reason": signal["exit_reason"]}

        # fecha o ciclo do round-trip quando a saída preencheu
        round_trip = None
        try:
            if is_exit and result["outcome"] in ("filled", "partial"):
                eng.transition(symbol, "EXIT_PENDING",
                                exit_reason=signal["exit_reason"])
                eng.transition(symbol, "CLOSED",
                               exit_reason=signal["exit_reason"])
                pnl = float(result["fill"]["price"]) - float(entry_vwap or 0)
                eng.transition(symbol, "PNL_FINAL")
                round_trip = {
                    "exit_state": eng.state_of(symbol),   # PNL_FINAL
                    "exit_reason_code": signal.get("exit_reason_code"),
                    "entry_vwap": entry_vwap,
                    "exit_price": result["fill"]["price"],
                    "pnl_per_unit": round(pnl, 10),
                }
            elif not is_exit and result["outcome"] in ("filled", "partial"):
                eng.transition(symbol, "OPEN")
            elif is_exit:
                eng.broker_rejected(symbol)   # saída não preencheu -> OPEN
        except ExitEngineError:
            round_trip = None  # estado já registradado em run anterior

        return {"outcome": result["outcome"], "signal_generated": True,
                "correlation_id": result["correlation_id"],
                "exit_reason": result.get("exit_reason"),
                "exit_reason_code": signal.get("exit_reason_code"),
                "exit_state": round_trip["exit_state"] if round_trip
                              else eng.state_of(symbol),
                "round_trip": round_trip,
                "fill": result.get("fill"),
                "remaining_qty": result.get("remaining_qty"),
                "events": [e["type"] for e in result["events"]],
                **_paper_meta()}

    @app.get("/v1/ops")
    def ops():
        """P0-07: snapshot operacional determinístico com ALERTAS."""
        _project_state()
        from observability.ops_status import snapshot
        return snapshot(
            store,
            positions=engine_state.state["positions"],
            market=market,
            mode="PAPER",
            live_trading_enabled=False,
            process_started_ms=_process_started_ms,
        )

    @app.get("/v1/state")
    def state():
        _project_state()
        status = engine_state.status()
        return {**status, "mode": "PAPER", "live_trading_enabled": False}

    @app.get("/v1/events")
    def events(limit: int = Query(100, ge=1, le=1000)):
        tail = store.events[-limit:]
        return {"count": len(tail), "total": len(store.events),
                "events": [{"id": e["event_id"], "seq": e["seq"],
                            "type": e["type"],
                            "correlation_id": e["correlation_id"],
                            "timestamp": e["ts"]} for e in tail]}

    @app.get("/v1/events/{correlation_id}")
    def events_chain(correlation_id: str):
        chain = store.get_by_correlation(correlation_id)
        if not chain:
            raise HTTPException(404, "nenhum evento com esse correlation_id")
        return {"correlation_id": correlation_id, "count": len(chain),
                "events": chain}

    @app.get("/v1/audit/verify")
    def audit_verify():
        ok, broken = store.verify_chain()
        return {"chain_ok": ok, "broken_seq": broken,
                "event_count": len(store.events), "mode": "PAPER",
                "live_trading_enabled": False}

    app.state.store = store
    app.state.registry = registry
    app.state.quant = quant
    return app


app = create_app()
