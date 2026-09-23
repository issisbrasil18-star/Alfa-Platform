# QSX-AOS RC 1.4 — Persistent Event Store + Replay + Recovery

RC 1.4 closes the institutional audit/recovery loop while remaining PAPER_ONLY.

## Guarantees

- SQLite append-only event store with WAL + synchronous FULL for persistent deployments.
- Monotonic event sequence.
- SHA-256 hash chain: each event commits to the previous event hash.
- Canonical JSON payload hashing.
- Idempotency keys to prevent duplicate events after retries/recovery.
- Portfolio snapshots/checkpoints with state hashes.
- Deterministic replay from authoritative `PAPER_FILL` and `MARKET_SNAPSHOT` events.
- Startup recovery rebuilds the in-memory PortfolioState from persisted events.
- Chain verification endpoint and evidence export.
- No exchange client, API key, live order or capital path is introduced.

## Event lineage

`Dataset → Feature → ResearchSignal → Alpha → Portfolio → Risk → PaperOrder → Fill → P&L → Event → Replay`

Every persisted event contains `event_id`, `event_type`, `sequence`, UTC timestamp,
correlation ID when supplied, `prev_hash`, and `event_hash`.

## Endpoints

- `GET /events`
- `GET /events/{correlation_id}`
- `GET /events/verify`
- `GET /events/export?correlation_id=...`
- `GET /snapshots`
- `GET /recovery/status`
- `GET /replay/{correlation_id}`

## Recovery model

On application startup the persisted event stream is replayed before the API serves
portfolio state. A corrupt hash chain is observable through `/events/verify`; the
system does not silently rewrite or repair history.

## Scope boundary

RC 1.4 uses SQLite as the reference persistent implementation. PostgreSQL/TimescaleDB,
backup/restore automation, distributed event ingestion and production HA remain later
infrastructure work. LIVE execution remains explicitly disabled.
