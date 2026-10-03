# Arquitetura QSX-AOS

## Visão geral

```
ALFA ÔMEGA
             ┌─────────────┴─────────────┐
             ▼                           ▼
      ┌──────────────┐            ┌────────────────┐
      │ QSX-AOS CORE │◄── REST/WS─┤ ZEUSTRADE      │
      │  (Projeto 1) │    eventos │ CONTROL (P2)   │
      └──────────────┘            └───────┬────────┘
                                          Mobile/Web/Base44
```

## Control Plane vs Trading Plane

- **Control Plane**: configuration, strategies, research, alpha governance,
  permissions, risk policies, administration.
- **Trading Plane**: market data, signals, portfolio, risk, execution,
  state, events, reconciliation.

## Fluxo de decisão (nenhuma etapa pode ser pulada)

```
Strategy → Signal → Alpha validation → Portfolio proposal
   → RiskSnapshot → Risk Governor → Supervisor → ExecutionIntent
   → Execution Gateway → Exchange → Fill → Event Store
   → State Engine → Reconciliation
```

## Fronteira IA determinística

```
AI Research Agents → AI Strategy Agents → AI Consensus (decisão única)
   → Deterministic Portfolio → Deterministic Risk → Deterministic Execution
```

A IA gera e avalia oportunidades; risco e execução permanecem
determinísticos e governados.

## Contratos

Interface entre o Core e o ZeusTrade (e entre componentes internos) é feita
exclusivamente pelos contratos versionados em `contracts/`
(`signal.v1`, `alpha.v1`, `portfolio.v1`, `risk.v1`, `execution.v1`,
`event.v1`). Versionar permite atualizar a interface sem quebrar o motor.

## Regras invioláveis

- Uma única autoridade por função (ver README).
- Nenhuma etapa do fluxo de decisão pode ser pulada.
- ZeusTrade e TriBot nunca executam direto na exchange.
- Nenhum segredo no Git; credenciais só por variável de ambiente.
- Event Store é a única verdade histórica; estado é derivado por replay.

## Execução live — defesa em profundidade (hard-gated)

O pipeline live é separado do pipeline paper e atravessa seis barreiras
fail-closed antes de qualquer ordem real:

```
LiveExecutionGateway.submit()
 1. Ativação tripla (Gate 9): ALFA_LIVE_ENABLED=1 + live_activation.json
    humano + chaves de vault — sem TODAS, o gateway nem se constrói
 2. Kill switch (Gate 4): arquivo presente ou ilegível = halted
 3. Hard limits (Gate 3): notional por ordem/global/posição, stop diário,
    rate — no CORE, com conversão para BRL se ALFA_RISK_CURRENCY=BRL
    (cotação obrigatória, fresca e positiva; senão VETO)
 4. Idempotência: client_order_id determinístico ALFA-<hash>; reenvio
    da mesma intenção não duplica ordem
 5. Conector (Gate 2): Binance Spot HMAC-SHA256, testnet por padrão;
    erro de envio é ambíguo → kill switch engajado
 6. Reconciliação (Gate 2): status remoto vs EventStore; divergência
    grave (REJECTED/EXPIRED) → halt automático
```

Todo passo registra eventos auditáveis (LIVE_ORDER_PLACED,
LIVE_RISK_VETO, LIVE_RECONCILIATION, KILL_SWITCH_ENGAGED/RELEASED,
LIVE_ACTIVATION_PENDING) no EventStore com correlation_id.

**Alerta geográfico (02/10/2026):** a Binance retorna HTTP 451 a partir do
Brasil (testnet e produção). O módulo de transporte
(`execution/live/connector.py`) é substituível; gateway, limites, kill
switch e reconciliação são independentes de corretora.

## Fronteira de moeda de risco

O risco é denominado em `risk_currency` (USD ou BRL). Em BRL, os limites
só valem com cotação `brl_per_usdt` presente, positiva e com idade
≤ `fx_max_age_seconds` (padrão 300). Cotação ausente/vencida = veto
fail-closed — nunca aproximação silenciosa.
