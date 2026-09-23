"""Gates RC 1.4 + INTEGRITY TEST do STRATEGY-01 (EventStore SQLite)."""
import sqlite3

import pytest

from core.event_store.event_store import EventStore, EventStoreError


def test_append_and_verify_chain(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    for i in range(5):
        store.append("strategy.health", {"i": i})
    ok, broken = store.verify_chain()
    assert ok and broken is None
    assert [e["seq"] for e in store.events] == [0, 1, 2, 3, 4]


def test_monotonic_sequence_and_prev_hash_linkage(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    a, _ = store.append("x", {"a": 1})
    b, _ = store.append("x", {"a": 2})
    assert b["seq"] == a["seq"] + 1
    assert b["prev_hash"] == a["event_hash"]


def test_duplicate_event_id_creates_no_second_event(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    first, created = store.append("x", {"a": 1}, event_id="evt-1")
    assert created
    again, created = store.append("x", {"a": 2}, event_id="evt-1")
    assert not created and again["event_id"] == "evt-1"
    assert len(store.events) == 1


def test_idempotency_key_prevents_duplicate_after_retry(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    first, c1 = store.append("x", {"idempotency_key": "k1"})
    retry, c2 = store.append("x", {"idempotency_key": "k1"}, event_id="other")
    assert c1 and not c2
    assert retry["event_id"] == first["event_id"]
    assert len(store.events) == 1


def test_persisted_telemetry_survives_reload(tmp_path):
    path = str(tmp_path / "events.db")
    store = EventStore(path)
    for i in range(3):
        store.append("strategy.health", {"idempotency_key": f"k{i}"})
    reloaded = EventStore(path)
    assert len(reloaded.events) == 3
    assert reloaded.verify_chain() == (True, None)
    assert reloaded.find_by_idempotency("k1") is not None


def test_direct_payload_corruption_is_detected(tmp_path):
    path = str(tmp_path / "events.db")
    store = EventStore(path)
    store.append("strategy.health", {"idempotency_key": "k0"})
    store.append("strategy.health", {"idempotency_key": "k1"})
    store.close()
    del store

    conn = sqlite3.connect(path)
    row = conn.execute("SELECT seq FROM events ORDER BY seq LIMIT 1").fetchone()
    conn.execute("UPDATE events SET payload = ? WHERE seq = ?",
                 ('{"idempotency_key": "tampered"}', row[0]))
    conn.commit()
    conn.close()

    with pytest.raises(EventStoreError):
        EventStore(path)


def test_deleted_row_breaking_chain_is_detected(tmp_path):
    path = str(tmp_path / "events.db")
    store = EventStore(path)
    store.append("x", {"a": 1})
    store.append("x", {"a": 2})
    store.close()
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM events WHERE seq = 0")
    conn.commit()
    conn.close()
    with pytest.raises(EventStoreError):
        EventStore(path)


def test_transaction_rollback_leaves_no_event(tmp_path):
    path = str(tmp_path / "events.db")
    store = EventStore(path)
    with pytest.raises(RuntimeError):
        with store.transaction():
            store.append("PAPER_FILL", {"instrument": "BTC", "side": "buy", "qty": 1})
            raise RuntimeError("abort")
    assert len(store.events) == 0
    assert EventStore(path).events == []  # nada persistido


def test_snapshots_persist_and_latest(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    store.save_snapshot(2, "hash-a", {"positions": {"BTC": 1}})
    store.save_snapshot(5, "hash-b", {"positions": {"BTC": 2}})
    snaps = store.snapshots()
    assert len(snaps) == 2
    assert store.latest_snapshot()["cursor_seq"] == 5


def test_export_by_correlation(tmp_path):
    store = EventStore(str(tmp_path / "events.db"))
    store.append("PAPER_FILL", {"instrument": "BTC"}, correlation_id="corr-1")
    store.append("PAPER_FILL", {"instrument": "ETH"}, correlation_id="corr-2")
    export = store.export("corr-1")
    assert export["event_count"] == 1
    assert export["chain_ok"] is True
    assert export["events"][0]["correlation_id"] == "corr-1"
