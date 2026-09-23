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
