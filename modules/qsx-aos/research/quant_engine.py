"""QSX-AOS — RC 1.0: Unified Quant Engine (path paper governado).

ResearchEngine/Swarm -> PortfolioBrain -> RiskGovernor ->
ExecutionSimulator -> PortfolioState -> EventStore

Invariâncias de governança:
1. Sinais permanecem RESEARCH_ONLY.
2. Nenhum alpha entra no path paper sem passport VALIDATED completo.
3. RiskGovernor é o gate de autorização obrigatório.
4. O simulador nunca chama exchange.
5. PortfolioState muda somente com fill simulado aceito.
6. O EventStore registra a cadeia completa com correlation_id.
7. live_trading_enabled permanece false.
"""
import hashlib

from alpha.registry import AlphaRegistry
from core.event_store.event_store import canonical_json
from execution.paper.simulator import ExecutionSimulator
from risk.governor import RiskGovernor

LIVE_TRADING_ENABLED = False


class QuantEngineError(Exception):
    """Violação de invariante do path governado."""


class PortfolioBrain:
    """Proposta determinística de posição (sem autoridade de risco)."""

    def __init__(self, max_weight=0.25):
        self.max_weight = max_weight

    def propose(self, signal, price, equity):
        target_notional = equity * self.max_weight * float(signal.get("strength", 1.0))
        qty = target_notional / price
        return {"instrument": signal["instrument"], "side": signal["side"],
                "qty": qty, "type": "market"}


class QuantEngine:
    def __init__(self, store, registry=None, risk_governor=None,
                 simulator=None, brain=None):
        self.store = store
        self.registry = registry or AlphaRegistry()
        self.risk = risk_governor or RiskGovernor()
        self.simulator = simulator or ExecutionSimulator()
        self.brain = brain or PortfolioBrain()
        self.positions = {}
        self.live_trading_enabled = LIVE_TRADING_ENABLED

    # ------------------------------------------------ candle fechado
    @staticmethod
    def validate_candle(candle):
        required = ("high", "low", "close")
        if not all(k in candle for k in required):
            return False, "candle sem campos obrigatórios"
        if candle.get("closed") is not True:
            return False, "candle não está fechado"
        return True, "candle fechado válido"

    # ------------------------------------------------ correlation id
    @staticmethod
    def correlation_id(alpha_id, signal_id, candle):
        blob = f"{alpha_id}|{signal_id}|{canonical_json(candle)}"
        return "corr-" + hashlib.sha256(blob.encode()).hexdigest()[:16]

    # ------------------------------------------------------- run
    def run(self, signal, candle, equity=10_000.0):
        """Executa o path governado. Cada etapa vira evento com correlation_id.
        Retorna o resultado com a cadeia de eventos emitidos."""
        alpha_id = signal.get("alpha_id")
        signal_id = signal.get("signal_id", "")
        corr = self.correlation_id(alpha_id, signal_id, candle)
        emitted = []

        def emit(event_type, payload):
            event, _ = self.store.append(event_type, payload, correlation_id=corr)
            emitted.append(event)
            return event

        if self.live_trading_enabled:
            raise QuantEngineError("invariante violada: live trading deve ser false")

        # 1. validação de candle fechado na fronteira do engine
        ok, reason = self.validate_candle(candle)
        emit("CANDLE_VALIDATED", {"ok": ok, "reason": reason, "instrument": signal.get("instrument")})
        if not ok:
            return {"correlation_id": corr, "outcome": "rejected_open_candle",
                    "reason": reason, "events": emitted}

        # 2. gate de passport: lifecycle == PAPER_ACTIVE (validação é campo separado)
        record = self.registry.get(alpha_id)
        gate = record is not None and record.is_active
        emit("SIGNAL_GATE", {"alpha_id": alpha_id, "signal_id": signal_id,
                             "passport_gate": gate,
                             "lifecycle": record.lifecycle if record else None})
        if not gate:
            return {"correlation_id": corr, "outcome": "rejected_no_validated_passport",
                    "reason": "alpha sem passport VALIDATED completo (PAPER_ACTIVE)",
                    "events": emitted}

        # 3. semântica spot: naked short bloqueado
        instrument = signal["instrument"]
        position = self.positions.get(instrument, 0.0)
        if signal["side"] == "sell" and float(signal.get("qty", 0)) > position:
            emit("SPOT_SEMANTICS_BLOCK", {"instrument": instrument,
                                          "position": position})
            return {"correlation_id": corr, "outcome": "rejected_naked_short",
                    "reason": "semântica spot: venda acima da posição", "events": emitted}

        # 4. proposta determinística do PortfolioBrain
        price = float(candle["close"])
        if signal["side"] == "sell":
            # saída fecha a posição INTEIRA (round-trip determinístico);
            # o sizing de entrada continua com o PortfolioBrain
            order = {"instrument": instrument, "side": "sell",
                     "qty": position, "type": "market"}
        else:
            order = self.brain.propose(signal, price, equity)
        emit("PORTFOLIO_PROPOSAL", order)

        # 5. RiskGovernor: autorização obrigatória
        approved, verdict, reason = self.risk.authorize(order, position, price)
        emit("RISK_DECISION", {"verdict": verdict, "reason": reason,
                               "order": order})
        if not approved:
            return {"correlation_id": corr, "outcome": "risk_veto",
                    "reason": reason, "events": emitted}

        # 6. ordem paper + simulador (nunca exchange)
        emit("PAPER_ORDER", order)
        result = self.simulator.execute(order, candle)

        # 7. fill simulado -> somente agora a posição muda
        fill = {"instrument": instrument, "side": order["side"],
                "qty": result.filled_qty, "price": result.avg_price,
                "fees": result.fees, "latency_ms": result.latency_ms,
                "impact_bps": result.impact_bps,
                "status": result.status, "maker": result.maker}
        emit("PAPER_FILL", fill)
        if result.filled_qty > 0:
            delta = result.filled_qty if order["side"] == "buy" else -result.filled_qty
            self.positions[instrument] = position + delta

        return {"correlation_id": corr, "outcome": result.status,
                "fill": fill, "remaining_qty": result.remaining_qty,
                "events": emitted}
