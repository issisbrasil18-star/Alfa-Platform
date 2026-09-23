# QSX-AOS RC 0.10 — Recovery & Integration

Recovered and adapted useful components from prior QSX-AOS/quant projects into the current architecture.

Integrated research-only components:
- L2 order book simulation
- queue/resting-order model
- partial-fill matching
- maker/taker fee model
- latency model
- market-impact model
- institutional guardrails
- operational state machine

No exchange connector, API key, live order route, or real-capital dependency was introduced.

Legacy code remains isolated under the recovery workspace; only reviewed/adapted modules are copied into the RC.
