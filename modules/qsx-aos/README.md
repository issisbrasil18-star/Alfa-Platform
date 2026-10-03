# QSX-AOS Core

**Alfa Ômega Quantitative Autonomous Operating System**

O núcleo soberano do ecossistema Alfa Ômega: research, inteligência/IA,
alpha governance, portfolio, risco, governança, execução e auditoria.
Toda decisão de trading do ecossistema passa por este projeto — nenhuma
interface executa direto na exchange.

> Interface do pipeline paper: `frontend/dashboard/` (neste repo, semente
> da camada ZeusTrade / Alfa Ômega Control, Projeto 2).

## Estrutura

```
qsx-aos-core/
├── core/            # eventos, event store, replay, snapshots, lineage
├── research/        # engine, validação, walk-forward, stress, cost model
├── intelligence/    # swarm, institucional, features, consenso
├── strategies/      # estratégias oficiais (TriBot: trend_hunter, scalper, mean_reversion)
├── alpha/           # passport, registry, champion/challenger, lifecycle
├── portfolio/       # brain, allocator, state
├── risk/            # governor, guardrails, attribution, state machine
├── governance/      # supervisor, circuit breaker, authorization, policies
├── execution/       # gateway, paper, testnet, live, reconciliation
├── market/          # data, ticks, orderbook, regimes
├── observability/   # métricas, health checks, tracing
├── config/          # configuração de ambientes
├── contracts/       # contratos versionados (signal.v1, risk.v1, ...)
├── archive/         # RCs antigos como referência histórica (não operacionais)
└── tests/
```

## Princípios

| Função | Autoridade única |
|---|---|
| Research | QSX Research |
| Estratégias | Strategy Layer |
| Alpha validation | Alpha Governance |
| Portfolio | Portfolio Brain |
| Risk | Risk Governor |
| Kill switch | Circuit Breaker |
| Veto operacional | Supervisor |
| Estado | State Engine |
| Verdade histórica | Event Store |
| Execução | Execution Gateway |

- **Uma autoridade por função.** Nenhuma estratégia (nem o TriBot) mantém
  risco, portfolio ou executor próprios.
- **Risco e execução são determinísticos.** A IA atua em research e na
  geração/avaliação de oportunidades; nunca na decisão final de risco ou
  execução.
- **Control Plane** (config, research, governance, policies) separado do
  **Trading Plane** (market data, sinais, portfolio, risco, execução, estado).
- **Nenhuma etapa do fluxo pode ser pulada:**
  Signal → Alpha validation → Portfolio proposal → RiskSnapshot →
  Risk Governor → Supervisor → ExecutionIntent → Gateway → Fill →
  Event Store → State Engine → Reconciliation.

## Comunicação com a interface (Projeto 2)

ZeusTrade / Alfa Ômega Control conversa com este núcleo **somente** via
REST/WebSocket/eventos usando os contratos versionados em `contracts/`.
Nunca por imports internos, e nunca executa direto na exchange.

## Status da migração

- [x] Estrutura soberana criada, contratos v1 definidos
- [x] **RC 1.3 — Alpha Passport v2 + Champion/Challenger**: 9 gates com
      evidência obrigatória, fingerprint sobre o conteúdo de evidência,
      Capacity/Stability falham fechado sem medição, VALIDATED declarado sem
      evidência é rejeitado, score de promoção determinístico (OOS, Sharpe,
      Profit Factor, drawdown, sensibilidade a custos)
- [x] **RC 1.4 — Persistent Event Store**: SQLite append-only com WAL +
      synchronous=FULL, sequência monotônica, hash chain SHA-256, idempotência
      por event_id e idempotency key, snapshots, recovery no startup,
      verificação de cadeia e exportação de evidência
- [x] **RC 1.5 — State Engine / Gate 1**: PortfolioState como projeção
      determinística do Event Store (única fonte de verdade), cursor
      monotônico, checkpoint com verificação de integridade, replay completo ==
      projeção viva, rollback não deixa evento para projeção, violação de
      ordenação falha fechado
- [x] **RC 0.7 — Research Engine**: chain de validação auditável
      (manifest → backtest → walk-forward → leakage → custo → Monte Carlo →
      stress → adversarial → validation gate → passport → champion/challenger);
      research sem passport VALIDATED não cria ordem paper
- [x] **RC 0.10 + RC 1.0 — Recovery + Unified Quant Engine**: simulador de
      microestrutura (livro L2 determinístico do candle, fila, partial fills,
      maker/taker, latência única determinística por ordem, market impact) e
      QuantEngine orquestrado: PortfolioBrain → RiskGovernor →
      ExecutionSimulator → PortfolioState → EventStore com correlation_id,
      validação de candle fechado na fronteira, naked short bloqueado (spot),
      invariante live_trading_enabled=false
- [x] **RC 1.1 — Institutional Validation**: indicadores EMA/RSI/ADX/OBV e
      classificação de regime (trending_up/trending_down/ranging), dados
      públicos de candles fechados, RESEARCH_ONLY
- [x] **RC 1.7 — Strategy Observability** (gate STRATEGY-01: TEST → FAILURE TEST
      → INTEGRITY TEST → PASS; gate report em docs/releases/): StrategyMonitor +
      HealthMonitor + EventStore, idempotência determinística, API read-only
- [x] **App consolidado paper ponta a ponta** (repo Alfa-Platform):
      FastAPI `/v1` + serviços de mercado/sinais + dashboard; autoridade
      permanece neste core (adapters de delegação no backend)
- [x] **Execução live hard-gated (DESATIVADA)** — Gates 2/3/4/9:
      `execution/live/connector.py` (Binance Spot HMAC-SHA256, idempotência
      por client_order_id, testnet por padrão, fail-closed);
      `execution/live/gateway.py` (ativação tripla: env flag +
      live_activation.json humano + chaves de vault; kill switch; hard
      limits; reconciliação com halt automático em divergência);
      `execution/live/kill_switch.py` (arquivo ilegível = halted, eventos
      auditáveis); `risk/live_limits.py` (notional por ordem/global/posição,
      stop diário, rate, **risco em BRL com cotação obrigatória/fresca/
      positiva, senão veto**); CLIs `scripts/activate_live.py` (rascunho
      auditável), `scripts/kill_switch.py`, `scripts/paper_cycler.py`,
      `scripts/testnet_check.py`
- [x] **Track record de paper (Gate 1)** — `observability/track_record.py`:
      relatório honesto do EventStore; marca PENDENTE o que os dados ainda
      não sustentam (90 dias de operação)
- [x] **Lógica de saída no alpha (round-trips)** — venda fecha a posição
      INTEIRA (sizing no engine, não no sinal); saídas determinísticas com
      prioridade stop-loss 2% > take-profit 4% > quebra de tendência
      (`backend/services/signals/confluence.py:build_exit`); RiskGovernor
      isenta saídas de redução do teto por ordem (vetar stop-loss não
      reduz risco); com posição aberta o ciclo só avalia saída
      (sem piramidação); VWAP de entrada derivado do EventStore
- [ ] **Fase 1** — fusão controlada do QSX v5.1 MARKET RC 1.6 com os
      componentes ainda superiores dos RC 0.1 / 1.0 / 1.4
- [ ] **Fase 2** — implementação dos contratos nos componentes
- [ ] **Fase 3** — TriBot como estratégias oficiais (controller reduzido a
      strategy coordinator)
- [ ] **Fase 4** — ligar ZeusTrade (FastAPI → QSX Core)

Correções obrigatórias na fusão: RiskSnapshot real (medido, não placeholder),
lineage Alpha/Signal/Order ponta a ponta, decisão única do swarm.

## Execução live — defesa em profundidade (hard-gated)

O modo live **existe no código e permanece desativado**. Nenhuma ordem real
pode ser enviada sem, em ordem: (1) `ALFA_LIVE_ENABLED=1` no ambiente,
(2) `live_activation.json` escrito e revisado por humano, (3) chaves vindas
de vault/ambiente, (4) kill switch limpo, (5) hard limits de risco no core
(convertidos para BRL se `ALFA_RISK_CURRENCY=BRL`), (6) reconciliação com
halt automático em divergência. Falha em qualquer camada = nenhuma ordem.

**Alerta (02/10/2026):** `testnet.binance.vision` e `api.binance.com`
respondem HTTP 451 (bloqueio geográfico) a partir do Brasil. Valide na
máquina de operação (`scripts/testnet_check.py`) ou substitua o módulo de
transporte por corretora acessível; o design do gateway é independente de
corretora.

Status por gate e critérios de aprovação: [`docs/LIVE_READINESS.md`](../../docs/LIVE_READINESS.md).

## Como rodar (RC 1.7 — telemetria)

```bash
pip install -r requirements.txt
uvicorn observability.api:app --port 8000
pytest tests/    # regressão completa (RC 1.3/1.4/1.5/1.7)
```

Endpoints read-only (todos reportam live_trading_enabled=false):
`/strategy/health` · `/events` · `/events/{correlation_id}` ·
`/events/verify` · `/events/export?correlation_id=...` · `/snapshots` ·
`/recovery/status` · `/replay/{correlation_id}` · `/state-engine/status`

Ver [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para o desenho completo e
[docs/ROADMAP_INSTITUCIONAL.md](docs/ROADMAP_INSTITUCIONAL.md) para o roteiro
de nível máximo (paper trading institucional: gates G0–G4, incrementos e
sequência de 90 dias).
