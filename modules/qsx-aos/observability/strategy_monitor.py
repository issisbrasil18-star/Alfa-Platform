"""QSX-AOS — RC 1.7 Strategy Observability.

Contrato (gate STRATEGY-01):
    StrategySignal -> StrategyMonitor -> StrategyHealthEvent
        -> HealthMonitor -> EventStore

Escopo congelado: PAPER_ONLY / RESEARCH_ONLY. Telemetria e evidência de
governança apenas — nunca gera ordem, nunca cria estratégia, nunca cria
modelo de IA.

Classificação de falha:
- timestamps inválidos/futuros        -> INVALID
- identidade de estratégia ausente    -> INVALID
- direction/confidence/score inválidos -> INVALID
- latency < 100ms                     -> OK
- latency 100-499ms                   -> DEGRADED
- latency >= 500ms                    -> CRITICAL

Integridade: idempotency key determinístico; telemetria duplicada não
cria um segundo evento.
"""
import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone

from core.event_store.event_store import EventStore

VALID_DIRECTIONS = ("long", "short")


def utcnow():
    return datetime.now(timezone.utc)


@dataclass
class StrategySignal:
    strategy_id: str = ""
    alpha_id: str = ""
    signal_id: str = ""
    model_id: str = ""
    direction: str = ""
    confidence: float = 0.0
    score: float = 0.0
    source_timestamp: object = None  # datetime (tz-aware) esperado
    reason_codes: list = field(default_factory=list)

    def idempotency_key(self):
        blob = "|".join([
            str(self.strategy_id or ""),
            str(self.alpha_id or ""),
            str(self.signal_id or ""),
            getattr(self.source_timestamp, "isoformat", lambda: "")(),
        ])
        return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class StrategyHealthEvent:
    event_id: str
    source_timestamp: str
    received_timestamp: str
    strategy_id: str
    alpha_id: str
    signal_id: str
    model_id: str
    direction: str
    confidence: float
    status: str
    latency_ms: float
    score: float
    reason_codes: list
    idempotency_key: str

    def payload(self):
        return asdict(self)


class StrategyMonitor:
    """Valida o sinal e classifica a telemetria. Puro: não toca no EventStore."""

    def evaluate(self, signal, received_timestamp=None):
        received = received_timestamp or utcnow()
        reasons = list(signal.reason_codes or [])
        latency_ms = None

        # --- identidade de estratégia (RC 1.7: ausente -> INVALID)
        for attr, code in (
            ("strategy_id", "MISSING_STRATEGY_ID"),
            ("alpha_id", "MISSING_ALPHA_ID"),
            ("signal_id", "MISSING_SIGNAL_ID"),
            ("model_id", "MISSING_MODEL_ID"),
        ):
            if not getattr(signal, attr, None):
                if code not in reasons:
                    reasons.append(code)

        # --- timestamps (RC 1.7: inválidos/futuros -> INVALID)
        source = signal.source_timestamp
        if not isinstance(source, datetime) or source.tzinfo is None:
            if "INVALID_SOURCE_TIMESTAMP" not in reasons:
                reasons.append("INVALID_SOURCE_TIMESTAMP")
        else:
            latency_ms = (received - source).total_seconds() * 1000.0
            if latency_ms < 0 and "FUTURE_SOURCE_TIMESTAMP" not in reasons:
                reasons.append("FUTURE_SOURCE_TIMESTAMP")

        # --- direction / confidence / score (RC 1.7: inválidos -> INVALID)
        if signal.direction not in VALID_DIRECTIONS:
            if "INVALID_DIRECTION" not in reasons:
                reasons.append("INVALID_DIRECTION")
        try:
            if not 0.0 <= float(signal.confidence) <= 1.0:
                reasons.append("INVALID_CONFIDENCE")
        except (TypeError, ValueError):
            reasons.append("INVALID_CONFIDENCE")
        try:
            if not 0.0 <= float(signal.score) <= 1.0:
                reasons.append("INVALID_SCORE")
        except (TypeError, ValueError):
            reasons.append("INVALID_SCORE")

        # --- status final
        if reasons:
            status = "INVALID"
        else:
            if latency_ms < 100:
                status = "OK"
            elif latency_ms < 500:
                status = "DEGRADED"
            else:
                status = "CRITICAL"

        idem = signal.idempotency_key()
        event_id = "she-" + hashlib.sha256(
            (idem + "|strategy.health").encode()).hexdigest()[:16]

        return StrategyHealthEvent(
            event_id=event_id,
            source_timestamp=source.isoformat() if isinstance(source, datetime) else "",
            received_timestamp=received.isoformat(),
            strategy_id=signal.strategy_id or "",
            alpha_id=signal.alpha_id or "",
            signal_id=signal.signal_id or "",
            model_id=signal.model_id or "",
            direction=signal.direction or "",
            confidence=signal.confidence,
            status=status,
            latency_ms=latency_ms,
            score=signal.score,
            reason_codes=reasons,
            idempotency_key=idem,
        )


class HealthMonitor:
    """Consome StrategyHealthEvent e persiste no EventStore (idempotente)."""

    def __init__(self, store: EventStore):
        self.store = store

    def ingest(self, event: StrategyHealthEvent):
        existing = self.store.find_by_idempotency(event.idempotency_key)
        if existing is not None:
            return existing, False
        stored, created = self.store.append(
            "strategy.health", event.payload(), event_id=event.event_id)
        return stored, created
