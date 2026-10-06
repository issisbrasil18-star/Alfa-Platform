"""QSX-AOS — Verificação de auditoria como ROTINA (P0-10).

Não basta ter `chain_ok` num endpoint: a auditoria precisa rodar em
ciclo, detectar falha em < 1 ciclo e ALERTAR — no EventStore e no
/v1/ops (via ops_status, que expõe AUDIT_ALERT).

Fail-closed: qualquer divergência (cadeia quebrada, evento de ordem
sem correlation_id, saída sem exit_reason, fill sem instrumento)
gera evento AUDIT_ALERT no próprio store e veredito FAIL.
"""

from core.event_store.event_store import EventStore


class AuditCheckError(Exception):
    """Auditoria falhou de forma irrecuperável (store ilegível)."""


# eventos de negócio que EXIGEM lineage completa
LINEAGE_REQUIRED = ("LIVE_ORDER_PLACED", "LIVE_ORDER_FILLED",
                    "PAPER_SIGNAL", "PAPER_FILL", "PAPER_RISK_VETO",
                    "KILL_SWITCH_ENGAGED", "LIVE_RECONCILIATION")

# vendas precisam de motivo de saída
EXIT_REQUIRED = ("PAPER_SIGNAL",)


class AuditCheck:
    def __init__(self, store: EventStore):
        self.store = store

    # ---------------------------------------------------------------- check
    def run(self, now_ms=None, emit_alert=True) -> dict:
        """Roda a auditoria completa e retorna relatório determinístico.

        FAIL -> emite AUDIT_ALERT no store (auditável, aparece no /v1/ops).
        """
        findings = []

        # 1) integridade da cadeia (recalcula do zero)
        try:
            ok, broken = self.store.verify_chain()
        except EventStoreError as exc:
            raise AuditCheckError(f"store ilegível: {exc}") from exc
        if not ok or broken is not None:
            findings.append({"code": "EVENT_CHAIN_BROKEN",
                             "detail": f"broken_seq={broken}"})

        # 2) lineage: evento de negócio sem correlation_id
        for event in self.store.events:
            if event["type"] in LINEAGE_REQUIRED and not event.get(
                    "correlation_id"):
                findings.append({
                    "code": "LINEAGE_MISSING",
                    "detail": f"{event['type']} seq={event['seq']} "
                              f"sem correlation_id"})

        # 3) saída sem motivo: sell sem exit_reason não fecha round-trip
        for event in self.store.by_type("PAPER_SIGNAL"):
            p = event["payload"] or {}
            if p.get("action") == "sell" and not p.get("exit_reason"):
                findings.append({
                    "code": "EXIT_REASON_MISSING",
                    "detail": f"sell seq={event['seq']} sem exit_reason"})

        # 4) fill sem instrumento/qty/price: não entra no track record
        for event in self.store.by_type("PAPER_FILL"):
            p = event["payload"] or {}
            if not (p.get("instrument") and p.get("qty") and p.get("price")):
                findings.append({
                    "code": "FILL_INCOMPLETE",
                    "detail": f"fill seq={event['seq']} campos ausentes"})

        verdict = "PASS" if not findings else "FAIL"

        if findings and emit_alert:
            # o alerta entra na própria cadeia (auditável e imutável)
            self.store.append("AUDIT_ALERT", {
                "idempotency_key": f"audit-{broken or 'lineage'}-"
                                   f"{len(self.store.events)}",
                "findings": findings, "verdict": verdict},
                correlation_id="audit")

        return {
            "verdict": verdict,
            "chain_ok": ok and broken is None,
            "broken_seq": broken,
            "events_audited": len(self.store.events),
            "findings": findings,
        }
