# QSX-AOS RC 1.0 — Unified Quant Engine

## Objective

RC 1.0 consolidates the governed paper-trading path into a single orchestration component:

`ResearchEngine / Research Swarm → PortfolioBrain → RiskGovernor → ExecutionSimulator → PortfolioState → EventStore`

The execution layer is simulation-only. No exchange client, API credential, wallet, or real capital is reachable from this engine.

## What changed

- Added `research/quant_engine.py` as the canonical governed paper orchestration layer.
- Added closed-candle validation at the engine boundary.
- Added deterministic L2 book seeding from candle liquidity for research simulation. This is explicitly an approximation, not reconstructed historical L2.
- Integrated the recovered microstructure simulator into the governed path: order book, depth consumption, impact, latency, fees and partial fills.
- Portfolio state is mutated only after a simulated fill.
- Every step is written to the append-only in-memory EventStore with a correlation ID.
- Spot semantics are enforced: naked SHORT is blocked.
- Fixed a latent PortfolioBrain promotion bug: active alpha is determined by `lifecycle == PAPER_ACTIVE`, while validation status remains a separate field.
- Fixed duplicate latency sampling in the simulator so one simulated order receives one deterministic latency sample.

## Governance invariants

1. Research signals remain `RESEARCH_ONLY`.
2. An alpha cannot enter the paper execution path without a `VALIDATED` passport.
3. RiskGovernor remains the mandatory authorization gate.
4. The simulator never calls an exchange.
5. PortfolioState changes only from accepted simulated fills.
6. EventStore records the complete decision/execution chain.
7. `live_trading_enabled` remains false.

## Validation

RC 1.0 test suite: **43 passed, 0 failed**.

The package should be considered a research/paper-trading engineering increment, not production-live software. Real historical L2 data, persistent EventStore, stronger risk controls, full order lifecycle, statistical validation and operational recovery remain subsequent gates.
