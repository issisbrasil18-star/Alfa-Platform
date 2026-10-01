# Archive

Referência histórica dos Release Candidates que precederam o QSX-AOS Core.
**Nada aqui é operacional.** O código vivo está nos módulos do repositório.

| Pasta | Papel na história |
|---|---|
| `rc-0.1/` | QSX RC 0.1 — event model, research, intelligence, portfolio, risk, execution, observability |
| `rc-1.0/` | Unified Quant Engine RC 1.0 — unified engine, market data, execution simulator, risk state machine, guardrails, institutional swarm, recovery |
| `rc-1.4/` | Persistent Event Store RC 1.4 — event store, hash chain, replay, snapshots, reconciliation, audit trail, alpha registry, passport, champion/challenger |
| `rc-1.6/` | QSX Core 5.1 MARKET RC 1.6 — **base da fusão** (market observability, tick, order book, heartbeat, supervisor, persistent circuit breaker, recovery, advanced risk attribution) |

Regra da fusão: parte do RC 1.6 e incorpora dos RCs anteriores **somente**
o que ainda for superior/necessário. Não copiar cegamente arquivos antigos.
