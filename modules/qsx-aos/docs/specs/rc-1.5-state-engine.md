# QSX-AOS RC 1.5 — State Engine / Gate 1

## Frozen scope

NO NEW FEATURES · NO LIVE CAPITAL · NO BYPASS · NO DIRECT AI → EXECUTION

This release formalizes `PortfolioState` as a deterministic projection of the
persistent Event Store. The Event Store remains the sole source of truth.

## Architecture

```text
Command
  ↓
Validate
  ↓
Persist Event
  ↓
COMMIT
  ↓
Publish
  ↓
State Engine Projection
```

The State Engine consumes committed events. It does not write authoritative
business state independently.

## Guarantees

- deterministic event ordering;
- event-id idempotency at projection level;
- monotonic projection cursor;
- checkpoint integrity verification;
- recovery from latest checkpoint plus remaining events;
- canonical state hashing;
- fail-closed ordering violations;
- rebuildable state after restart;
- non-state events remain in Event Store without accidental state mutation.

## Authoritative state events

Current portfolio projection handles:

- `PAPER_FILL`
- `MARKET_SNAPSHOT`

All other persisted events are retained by Event Store and intentionally do not
mutate the portfolio projection until a dedicated projection contract exists.

## Gate evidence

Required evidence:

1. empty state → full replay equals live projection;
2. checkpoint → remaining replay equals full replay;
3. duplicate event ID does not double apply;
4. corrupted checkpoint is rejected;
5. ordering violation fails closed;
6. Event Store transaction rollback leaves no event available for projection;
7. compile and complete test suite pass.

## Safety

No exchange trading endpoint, API key, live order route, or real capital is
introduced by this release.

## API evidence

`GET /state-engine/status` exposes the projection cursor and canonical state
hash without exposing a new execution capability.
