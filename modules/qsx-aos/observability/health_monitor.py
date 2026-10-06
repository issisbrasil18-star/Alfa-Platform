"""HealthMonitor — persiste MARKET_HEALTH_CHECK no EventStore do core.

RC 1.6 MARKET: telemetria de saúde de mercado (latência de tick,
profundidade/imbalance/spread do livro) gravada com idempotência —
o mesmo evento nunca duplica telemetria. Adaptado ao EventStore
canônico (cadeia hash, idempotency_key no payload).
"""
from __future__ import annotations


class HealthMonitor:
    """Registra MarketHealthEvent de forma idempotente e auditável."""

    def __init__(self, event_store):
        self.event_store = event_store

    def record(self, event):
        """Grava o evento; reenvio do mesmo evento NÃO duplica
        (idempotency_key derivado do conteúdo). Retorna (evento, created)."""
        payload = event.to_dict()
        payload["idempotency_key"] = event.idempotency_key()
        return self.event_store.append(event.event_type, payload,
                                       correlation_id=event.event_id)

    def check(self, event):
        return self.record(event)
