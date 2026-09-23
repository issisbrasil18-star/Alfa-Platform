"""RC 1.5 — Gate 1: evidência obrigatória (1-7)."""
import pytest

from core.event_store.event_store import EventStore
from core.state_engine import StateEngine, StateEngineError


def fill(seq_side, qty, event_id=None, instrument="BTCUSDT"):
    return {
        "event_id": event_id or f"f{qty}-{seq_side}",
        "type": "PAPER_FILL", "version": "event.v1", "ts": "2026-09-21T12:00:00+00:00",
        "seq": 0, "correlation_id": None, "idempotency_key": None,
        "prev_hash": "x", "event_hash": "y",
        "payload": {"instrument": instrument, "side": seq_side, "qty": qty, "price": 60000},
    }


def _store_with_fills(path=None):
    store = EventStore(path)
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "buy", "qty": 0.5, "price": 60000})
    store.append("STRATEGY_SIGNAL", {"note": "não-estado"})  # retido, sem mutar projeção
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "sell", "qty": 0.2, "price": 61000})
    store.append("MARKET_SNAPSHOT", {"BTCUSDT": 61000})
    return store


# 1. estado vazio -> replay completo == projeção viva
def test_full_replay_equals_live_projection(tmp_path):
    store = _store_with_fills(str(tmp_path / "e.db"))
    live = StateEngine(store, auto_recover=False)
    live.project()
    fresh = StateEngine(store, auto_recover=False)
    fresh.rebuild()
    assert fresh.state_hash() == live.state_hash()
    assert fresh.state["positions"] == {"BTCUSDT": 0.3}


# 2. checkpoint -> replay restante == replay completo
def test_checkpoint_plus_remaining_equals_full_replay(tmp_path):
    store = _store_with_fills(str(tmp_path / "e.db"))
    live = StateEngine(store, auto_recover=False)
    live.project()
    live.checkpoint()
    store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "buy", "qty": 1.0, "price": 62000})
    live.project()
    live.checkpoint()

    resumed = StateEngine(store)  # recovery: último checkpoint + restantes
    assert resumed.state_hash() == live.state_hash()
    assert resumed.cursor == live.cursor


# 3. event_id duplicado não aplica duas vezes
def test_duplicate_event_id_does_not_double_apply():
    class StubStore:
        def __init__(self, events):
            self.events = events
        def events_from(self, seq):
            return [e for e in self.events if e["seq"] >= seq]
        def latest_snapshot(self):
            return None

    dup = dict(fill("buy", 0.5))
    second = dict(dup)
    second["seq"] = 1  # mesmo event_id, seq diferente (bug de retry simulado)
    engine = StateEngine(StubStore([dup, second]), auto_recover=False)
    engine.project()
    assert engine.state["positions"]["BTCUSDT"] == 0.5  # aplicado uma vez


# 4. checkpoint corrompido é rejeitado
def test_corrupted_checkpoint_is_rejected(tmp_path):
    store = _store_with_fills(str(tmp_path / "e.db"))
    engine = StateEngine(store, auto_recover=False)
    engine.project()
    engine.checkpoint()
    import sqlite3
    conn = sqlite3.connect(str(tmp_path / "e.db"))
    conn.execute("UPDATE snapshots SET state = ? WHERE id = (SELECT MAX(id) FROM snapshots)",
                 ('{"positions": {"BTCUSDT": 999}}',))
    conn.commit()
    conn.close()
    with pytest.raises(StateEngineError):
        StateEngine(store)


# 5. violação de ordenação falha fechado
def test_ordering_violation_fails_closed():
    class GapStore:
        def __init__(self, events):
            self.events = events
        def events_from(self, seq):
            return [e for e in self.events if e["seq"] >= seq]
        def latest_snapshot(self):
            return None

    a = fill("buy", 0.5); a["seq"] = 0
    b = fill("sell", 0.2); b["seq"] = 5  # buraco na sequência
    engine = StateEngine(GapStore([a, b]), auto_recover=False)
    with pytest.raises(StateEngineError):
        engine.project()


# 6. rollback do Event Store deixa evento indisponível para projeção
def test_rollback_leaves_no_event_for_projection(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    with pytest.raises(RuntimeError):
        with store.transaction():
            store.append("PAPER_FILL", {"instrument": "BTCUSDT", "side": "buy", "qty": 1})
            raise RuntimeError("abort")
    engine = StateEngine(store, auto_recover=False)
    engine.project()
    assert engine.cursor == -1
    assert engine.state["positions"] == {}


# 7. eventos não-estado ficam retidos sem mutar a projeção
def test_non_state_events_do_not_mutate_projection(tmp_path):
    store = EventStore(str(tmp_path / "e.db"))
    store.append("STRATEGY_SIGNAL", {"a": 1})
    store.append("RISK_DECISION", {"b": 2})
    engine = StateEngine(store)
    assert engine.state["positions"] == {}
    assert len(store.events) == 2  # retidos no Event Store


# status expõe cursor e hash canônico sem nova capability
def test_status_exposes_cursor_and_hash(tmp_path):
    store = _store_with_fills(str(tmp_path / "e.db"))
    engine = StateEngine(store)
    status = engine.status()
    assert status["cursor"] == 3
    assert len(status["state_hash"]) == 64
    assert status["positions"] == {"BTCUSDT": 0.3}
