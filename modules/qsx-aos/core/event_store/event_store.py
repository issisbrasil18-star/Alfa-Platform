"""QSX-AOS Core — Persistent Event Store (RC 1.4).

SQLite append-only com WAL + synchronous=FULL, sequência monotônica,
hash chain SHA-256 (cada evento compromete o hash do anterior), hashing
canônico de payload JSON, idempotência por event_id e idempotency key,
snapshots/checkpoints com hash de estado, verificação de cadeia e
exportação de evidência.

PAPER_ONLY: nenhum cliente de exchange, API key, ordem live ou rota de
capital é introduzido por este módulo.
"""
import hashlib
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone


class EventStoreError(Exception):
    """Corrupção ou inconsistência detectada no event store."""


def canonical_json(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


class EventStore:
    GENESIS = "0" * 64
    VERSION = "event.v1"

    _SCHEMA = """
    CREATE TABLE IF NOT EXISTS events (
        seq             INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id        TEXT NOT NULL UNIQUE,
        event_type      TEXT NOT NULL,
        version         TEXT NOT NULL,
        ts              TEXT NOT NULL,
        correlation_id  TEXT,
        idempotency_key TEXT UNIQUE,
        prev_hash       TEXT NOT NULL,
        event_hash      TEXT NOT NULL,
        payload         TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
    CREATE INDEX IF NOT EXISTS idx_events_corr ON events(correlation_id);
    CREATE TABLE IF NOT EXISTS snapshots (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        cursor_seq INTEGER NOT NULL,
        state_hash TEXT NOT NULL,
        state      TEXT NOT NULL
    );
    """

    def __init__(self, path=None):
        self._lock = threading.RLock()
        self._path = path or ":memory:"
        try:
            self._conn = sqlite3.connect(
                self._path, isolation_level=None, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL")
            self._conn.executescript(self._SCHEMA)
        except sqlite3.DatabaseError as exc:
            raise EventStoreError(
                f"event store inacessível ou corrompido ({self._path}): {exc}") from exc
        self._in_tx = False
        self._pending = []
        self.events = []
        self._reload()

    # ------------------------------------------------------------------ hash
    @staticmethod
    def _hash_event(seq, prev_hash, event_id, event_type, payload):
        blob = f"{seq}|{prev_hash}|{event_id}|{event_type}|{canonical_json(payload)}"
        return hashlib.sha256(blob.encode()).hexdigest()

    # ---------------------------------------------------------- transaction
    @contextmanager
    def transaction(self):
        with self._lock:
            if self._in_tx:
                raise EventStoreError("transação já aberta")
            self._in_tx = True
            self._conn.execute("BEGIN")
            try:
                yield self
                self._conn.execute("COMMIT")
                self.events.extend(self._pending)
                self._pending = []
            except BaseException:
                self._conn.execute("ROLLBACK")
                self._pending = []
                raise
            finally:
                self._in_tx = False

    def _commit(self):
        if not self._in_tx:
            self._conn.execute("COMMIT")

    def _rollback(self):
        if not self._in_tx:
            self._conn.execute("ROLLBACK")

    # ---------------------------------------------------------------- append
    def append(self, event_type, payload, event_id=None, correlation_id=None):
        """Anexa um evento. Retorna (evento, created).

        Idempotente: mesmo event_id OU mesmo idempotency_key no payload
        não cria segunda entrada (proteção contra retry/recovery).
        """
        if not isinstance(payload, dict):
            raise TypeError("payload deve ser um dict")
        idem = payload.get("idempotency_key")
        with self._lock:
            if not self._in_tx:
                self._conn.execute("BEGIN")
            try:
                row = self._conn.execute(
                    "SELECT seq, event_hash FROM events ORDER BY seq DESC LIMIT 1"
                ).fetchone()
                seq = (row["seq"] + 1) if row else 0
                prev_hash = row["event_hash"] if row else self.GENESIS
                event_id = event_id or f"evt-{seq:08d}"
                ts = datetime.now(timezone.utc).isoformat()
                event_hash = self._hash_event(
                    seq, prev_hash, event_id, event_type, payload)
                self._conn.execute(
                    "INSERT INTO events (event_id, event_type, version, ts,"
                    " correlation_id, idempotency_key, prev_hash, event_hash,"
                    " payload, seq) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (event_id, event_type, self.VERSION, ts, correlation_id,
                     idem, prev_hash, event_hash, canonical_json(payload), seq))
                self._commit()
            except sqlite3.IntegrityError:
                self._rollback()
                existing = self._find_existing(event_id, idem)
                if existing is not None:
                    return existing, False
                raise
            event = {
                "event_id": event_id, "type": event_type, "version": self.VERSION,
                "ts": ts, "seq": seq, "correlation_id": correlation_id,
                "idempotency_key": idem, "prev_hash": prev_hash,
                "event_hash": event_hash, "payload": payload,
            }
            if self._in_tx:
                self._pending.append(event)
            else:
                self.events.append(event)
            return event, True

    def _find_existing(self, event_id, idem):
        row = self._conn.execute(
            "SELECT * FROM events WHERE event_id = ? OR (idempotency_key IS ? AND idempotency_key IS NOT NULL)",
            (event_id, idem)).fetchone()
        if row is None:
            return None
        return self._row_to_event(row)

    # -------------------------------------------------------------- consultas
    @staticmethod
    def _row_to_event(row):
        return {
            "event_id": row["event_id"], "type": row["event_type"],
            "version": row["version"], "ts": row["ts"], "seq": row["seq"],
            "correlation_id": row["correlation_id"],
            "idempotency_key": row["idempotency_key"],
            "prev_hash": row["prev_hash"], "event_hash": row["event_hash"],
            "payload": json.loads(row["payload"]),
        }

    def _reload(self):
        with self._lock:
            try:
                rows = self._conn.execute(
                    "SELECT * FROM events ORDER BY seq").fetchall()
            except sqlite3.DatabaseError as exc:
                raise EventStoreError(
                    f"event store corrompido ({self._path}): {exc}") from exc
            self.events = [self._row_to_event(r) for r in rows]
            ok, broken = self.verify_chain()
            if not ok:
                raise EventStoreError(
                    f"corrupção detectada na cadeia no evento seq={broken} ({self._path})")

    def events_from(self, seq):
        return [e for e in self.events if e["seq"] >= seq]

    def find_by_idempotency(self, idempotency_key):
        for event in self.events:
            if event["idempotency_key"] == idempotency_key:
                return event
        return None

    def by_type(self, event_type):
        return [e for e in self.events if e["type"] == event_type]

    def get_by_correlation(self, correlation_id):
        return [e for e in self.events if e["correlation_id"] == correlation_id]

    # ----------------------------------------------------------- integridade
    def verify_chain(self):
        """Retorna (ok, broken_seq). Recalcula a cadeia inteira."""
        prev_hash = self.GENESIS
        for index, event in enumerate(self.events):
            if event["seq"] != index:
                return False, event["seq"]
            if event["prev_hash"] != prev_hash:
                return False, event["seq"]
            expected = self._hash_event(
                event["seq"], prev_hash, event["event_id"],
                event["type"], event["payload"])
            if event["event_hash"] != expected:
                return False, event["seq"]
            prev_hash = event["event_hash"]
        return True, None

    # ---------------------------------------------------------- snapshots
    def save_snapshot(self, cursor_seq, state_hash, state):
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                self._conn.execute(
                    "INSERT INTO snapshots (created_at, cursor_seq, state_hash, state)"
                    " VALUES (?,?,?,?)",
                    (datetime.now(timezone.utc).isoformat(), cursor_seq,
                     state_hash, canonical_json(state)))
                self._commit()
            except BaseException:
                self._rollback()
                raise

    def latest_snapshot(self):
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                return None
            return {"id": row["id"], "created_at": row["created_at"],
                    "cursor_seq": row["cursor_seq"], "state_hash": row["state_hash"],
                    "state": json.loads(row["state"])}

    def snapshots(self):
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM snapshots ORDER BY id").fetchall()
            return [{"id": r["id"], "created_at": r["created_at"],
                     "cursor_seq": r["cursor_seq"], "state_hash": r["state_hash"],
                     "state": json.loads(r["state"])} for r in rows]

    # ------------------------------------------------------------ evidência
    def export(self, correlation_id=None):
        events = (self.get_by_correlation(correlation_id)
                  if correlation_id else self.events)
        ok, broken = self.verify_chain()
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "store": self._path,
            "correlation_id": correlation_id,
            "chain_ok": ok,
            "broken_seq": broken,
            "event_count": len(events),
            "events": events,
        }

    def close(self):
        with self._lock:
            self._conn.close()
