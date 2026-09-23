"""QSX-AOS Core — State Engine (RC 1.5, Gate 1).

PortfolioState é uma projeção determinística do Event Store persistente.
O Event Store permanece a única fonte de verdade: o State Engine consome
eventos committed e nunca escreve estado de negócio autoritativo por conta própria.

Escopo congelado: NO NEW FEATURES · NO LIVE CAPITAL · NO BYPASS ·
NO DIRECT AI -> EXECUTION.
"""
import hashlib

from core.event_store.event_store import EventStore, EventStoreError, canonical_json


class StateEngineError(Exception):
    """Violação de ordenação ou checkpoint corrompido — falha fechada."""


class StateEngine:
    STATE_EVENT_TYPES = ("PAPER_FILL", "MARKET_SNAPSHOT")

    def __init__(self, store: EventStore, auto_recover=True):
        self.store = store
        self.cursor = -1
        self.state = self._empty_state()
        self._applied = set()
        self.last_recovery = None
        if auto_recover:
            self.recover()

    # ---------------------------------------------------------------- estado
    @staticmethod
    def _empty_state():
        return {"positions": {}, "last_market": None}

    def _apply(self, event):
        """Aplica um evento autoritativo de estado. Outros eventos ficam
        retidos no Event Store sem mutar a projeção (contrato RC 1.5)."""
        etype = event["type"]
        payload = event["payload"]
        if etype == "PAPER_FILL":
            instrument = payload["instrument"]
            qty = float(payload["qty"])
            delta = qty if payload["side"] in ("buy", "long") else -qty
            current = self.state["positions"].get(instrument, 0.0)
            self.state["positions"][instrument] = current + delta
        elif etype == "MARKET_SNAPSHOT":
            self.state["last_market"] = payload
        # eventos não-estado: intencionalmente ignorados

    # -------------------------------------------------------------- projeção
    def project(self):
        """Consome eventos committed em ordem determinística. Falha fechada
        em violação de ordenação; idempotente por event_id na projeção."""
        for event in self.store.events_from(self.cursor + 1):
            if event["seq"] != self.cursor + 1:
                raise StateEngineError(
                    f"violação de ordenação: esperado seq {self.cursor + 1},"
                    f" obtido seq {event['seq']}")
            if event["event_id"] not in self._applied:
                self._apply(event)
                self._applied.add(event["event_id"])
            self.cursor = event["seq"]

    # -------------------------------------------------------------- hashing
    def state_hash(self):
        """Hash canônico do estado projetado."""
        return hashlib.sha256(canonical_json(self.state).encode()).hexdigest()

    # ----------------------------------------------------------- checkpoints
    def checkpoint(self):
        self.store.save_snapshot(self.cursor, self.state_hash(), self.state)

    def recover(self):
        """Recovery: parte do último checkpoint íntegro + eventos restantes.
        Checkpoint corrompido é rejeitado (nunca reescrito ou 'reparado')."""
        snapshot = self.store.latest_snapshot()
        from_checkpoint = False
        if snapshot is not None:
            recomputed = hashlib.sha256(
                canonical_json(snapshot["state"]).encode()).hexdigest()
            if recomputed != snapshot["state_hash"]:
                raise StateEngineError(
                    "checkpoint corrompido rejeitado: hash de estado divergente")
            if snapshot["cursor_seq"] > len(self.store.events) - 1:
                raise StateEngineError(
                    "checkpoint corrompido rejeitado: cursor à frente do stream")
            self.state = snapshot["state"]
            self.cursor = snapshot["cursor_seq"]
            self._applied = {
                e["event_id"] for e in self.store.events_from(0)
                if e["seq"] <= self.cursor}
            from_checkpoint = True
        else:
            self.state = self._empty_state()
            self.cursor = -1
            self._applied = set()
        self.project()
        self.last_recovery = {
            "from_checkpoint": from_checkpoint,
            "cursor": self.cursor,
            "state_hash": self.state_hash(),
        }
        return self.last_recovery

    def rebuild(self):
        """Replay completo do estado vazio (evidência 1 do gate)."""
        self.state = self._empty_state()
        self.cursor = -1
        self._applied = set()
        self.project()
        return self.state

    # --------------------------------------------------------------- status
    def status(self):
        return {
            "cursor": self.cursor,
            "state_hash": self.state_hash(),
            "applied_events": len(self._applied),
            "positions": dict(self.state["positions"]),
        }
