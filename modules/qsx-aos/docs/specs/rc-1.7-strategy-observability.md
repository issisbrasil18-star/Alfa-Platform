# QSX-AOS — RC 1.7 Strategy Observability

## Gate
**STRATEGY-01 — StrategyMonitor + EventStore → TEST → FAILURE TEST → INTEGRITY TEST → PASS**

## Scope frozen
- PAPER_ONLY / RESEARCH_ONLY.
- No exchange credentials.
- No live execution.
- No new trading strategy.
- No new AI model.
- StrategyMonitor is telemetry/governance evidence only.

## Contract
`StrategySignal → StrategyMonitor → StrategyHealthEvent → HealthMonitor → EventStore`

Every health event carries:
- event_id
- source_timestamp
- received_timestamp
- strategy_id
- alpha_id
- signal_id
- model_id
- direction
- confidence
- status
- latency_ms
- score
- reason_codes

## Failure behavior
- invalid/future timestamps → INVALID
- missing strategy identity → INVALID
- invalid direction/confidence/score → INVALID
- latency <100ms → OK
- latency 100–499ms → DEGRADED
- latency >=500ms → CRITICAL

## Integrity
- deterministic idempotency key
- duplicate telemetry does not create a second event
- EventStore hash-chain verification remains authoritative
- persisted telemetry survives EventStore reload
- direct corruption is detected

## API
`GET /strategy/health` exposes a read-only PAPER telemetry endpoint.
It never creates an order and explicitly reports `live_trading_enabled=false`.

Market endpoints from MARKET-01 remain available:
- `GET /market/health/tick`
- `GET /market/health/order-book`

## Validation
- pytest: PASS
- compileall: PASS
- all previous State Engine + Audit Trail + Market tests retained in the unified tree.
