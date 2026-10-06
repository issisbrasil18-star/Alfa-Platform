# Live Readiness Gate Checklist & Production Audit Standard

> **CURRENT SYSTEM STATUS: PAPER_ONLY / RESEARCH EDITION**  
> **CRITICAL NOTICE:** NONE of the 10 gates documented below are currently passed. This software platform is strictly configured for research, historical backtesting, and paper execution simulation. Real-money live trading is disabled and completely unsupported in this release.

Before any deployment against real exchange accounts or live capital is authorized, **ALL TEN (10)** of the following gates must be formally satisfied, audited, and signed off.

---

## Status da implementação (01/10/2026)

Código implementado nesta release (com testes) — **nenhum gate APROVADO ainda**:

| Gate | Código | Aprovação |
|---|---|---|
| 1. Track record paper | `observability/track_record.py` + `scripts/paper_cycler.py`; round-trips implementados (stop 2% / realize 4% / tendência; venda fecha posição inteira) | PENDENTE — exige 90 dias de operação contínua e métricas positivas |
| 2. Conector live + reconciliação | `modules/qsx-aos/execution/live/connector.py` (Binance, HMAC, testnet) e `okx.py` (OKX v5, HMAC+passphrase, DEMO) com a MESMA interface + `gateway.py` (reconcile com halt automático) | PENDENTE — requer validação em demo/testnet com chaves do owner |
| 2b. Conectividade | `scripts/testnet_check.py` (**default agora: `--exchange okx`**, ping + drift + conta assinada opcional; `--exchange binance` legado); dados de mercado Coinbase (`MARKET_DATA_SOURCE=coinbase`) | OKX VERIFICADO ACESSÍVEL DO BR (04/10/2026): ping 200, drift ~54 ms; conta demo ainda PENDENTE (chaves do owner) |
| 3. Hard limits de risco | `modules/qsx-aos/risk/live_limits.py` (notional por ordem/global/posição, stop diário, rate) — aplicado no core, fail-closed; suporte a **BRL com cotação fail-closed** (`ALFA_RISK_CURRENCY=BRL`) | PENDENTE — valores finais dependem do track record |
| 3b. ExecutionAuthorization (P0-01) | `execution/live/authorization.py` — token assinado HMAC, expirável (TTL 60s), ligado a signal_id/risk_decision_id; gateway exige token válido antes de qualquer ordem; rejeição auditada (`LIVE_AUTH_REJECTED`); `ALFA_AUTH_SIGNING_KEY` obrigatória no build | ✅ IMPLEMENTADO (06/10/2026, 13 testes) |
| 4. Kill switch | `modules/qsx-aos/execution/live/kill_switch.py` + `scripts/kill_switch.py` (status/engage/release, fail-closed em arquivo ilegível) | PENDENTE — requer exercício operacional documentado |
| 5. Segredos em vault | conectores leem APENAS env/vault; `.env.example` proíbe chaves; nenhuma chave no código | PENDENTE — definir vault real |
| 9. Ativação humana explícita | `scripts/activate_live.py` escreve rascunho auditável; gateway exige env flag + arquivo + chaves (triplo) | PENDENTE — ato humano |
| 6/7/8/10 | observabilidade/alertas, runbook, jurídico e capital incremental | NÃO implementados nesta release |

Aprovar um gate exige evidência real de operação, não apenas código.

---

## Live Readiness Gates

### Gate 1: Paper Trading Track Record
- **Requirement:** Demonstrated operational stability and positive risk-adjusted performance in simulated trading.
- **Acceptance Criteria:**
  - Minimum continuous paper execution period of **>= 90 days** without engine crash or state corruption.
  - Positive risk-adjusted return profile (Sharpe Ratio >= 1.5, Sortino Ratio >= 2.0).
  - Maximum observed drawdown strictly within pre-defined portfolio risk targets (< 10%).
  - Fully documented trade log audit verifying simulated fills match historic slippage models.

### Gate 2: Full Live Exchange Integration & Reconciliation
- **Requirement:** Complete live execution architecture implemented, peer-reviewed, and stress-tested.
- **Acceptance Criteria:**
  - Robust exchange connector supporting authenticated REST and WebSocket order lifecycle operations.
  - Low-latency WebSocket market data feeds with automatic reconnection and sequence gap detection.
  - Asynchronous order lifecycle state machine handling pending, filled, partial, canceled, and rejected states.
  - Automated continuous reconciliation loop matching exchange balance/positions with local StateEngine.
  - Crash recovery engine capable of reconstructing pending state upon daemon restart.

### Gate 3: Invariant Core Risk Controls (RiskGovernor)
- **Requirement:** Hard risk limits hardcoded and enforced strictly inside `modules/qsx-aos/risk/governor.py` — NEVER in the user interface or frontend.
- **Acceptance Criteria:**
  - Per-order notional cap and total global exposure limit.
  - Hard daily loss kill-switch triggering automatic strategy pause upon threshold breach.
  - Maximum concurrent position limits per asset and strategy.
  - Strict order rate-limiting (orders per second/minute) to prevent API ban or runaway loops.
  - Risk Governor veto logic cannot be bypassed by any API route or configuration flag.

### Gate 4: Verified Emergency Kill Switch
- **Requirement:** Instant manual and automated emergency circuit breaker to halt order placement and cancel open orders.
- **Acceptance Criteria:**
  - Tested kill-switch command that cancels all active orders across all venues within 1 second.
  - Hard panic button reachable via backend API with sub-second execution.
  - Automated kill trigger on loss of exchange WebSocket connection or repeated network timeouts.

### Gate 5: Vault-Based Secrets Management & API Permissions
- **Requirement:** Zero plaintext secrets in repository, environment files, or logs.
- **Acceptance Criteria:**
  - Exchange API keys stored exclusively in an encrypted secrets manager (e.g., HashiCorp Vault, AWS Secrets Manager).
  - Absolutely NO API keys present in `.env`, codebase, Docker images, or version control.
  - API key permissions strictly limited to spot/futures trading; **withdrawal permissions explicitly disabled** on exchange end.
  - IP allowlisting configured on exchange API key settings restricting access to verified static server IPs.

### Gate 6: Observability, Metrics & System Alerting
- **Requirement:** Comprehensive real-time monitoring and alerting infrastructure.
- **Acceptance Criteria:**
  - Real-time alerting for event chain breaks, order fill gaps, latency spikes, and RiskGovernor veto spikes.
  - Structured audit trail logging all state transitions, signals, risk checks, and execution events.
  - Metrics integration for engine event loop delay, websocket message queue depth, and memory consumption.

### Gate 7: Operational Runbook & Disaster Recovery
- **Requirement:** Documented and dry-run tested procedures for operations and incident handling.
- **Acceptance Criteria:**
  - Step-by-step runbook for system start, graceful shutdown, state snapshotting, and database maintenance.
  - Disaster recovery plan for exchange outage, network partition, and corrupted SQLite/EventStore state.
  - Manual intervention playbook detailing procedures for emergency position liquidation and order cancellation.

### Gate 8: Regulatory, Tax & Legal Compliance
- **Requirement:** Full legal and regulatory review for operating algorithmic trading infrastructure.
- **Acceptance Criteria:**
  - Review of local market regulations and licensing requirements in the operator's jurisdiction.
  - Tax compliance integration for logging cost basis, realized gains, and transaction histories.

### Gate 9: Explicit Human Activation & Audit Logging
- **Requirement:** Live trading activation requires deliberate, authenticated human action.
- **Acceptance Criteria:**
  - Live mode cannot be enabled by default, default config files, or environment fallback.
  - Activation requires explicit multi-factor authenticated configuration override logged in immutable audit store.
  - System startup defaults to PAPER execution if any live parameter is ambiguous or missing.

### Gate 10: Incremental Capital Deployment Strategy
- **Requirement:** Phased roll-out starting with Minimum Viable Capital (MVC).
- **Acceptance Criteria:**
  - Stage 1: Micro-capital deployment (1% of target fund) for 14 days to test real slippage and latency.
  - Stage 2: Phased scaling in 25% increments contingent on passing daily reconciliation and performance audits.
  - Automated circuit breaker resetting capital allocation to zero upon unexpected drawdown or tracking error.
