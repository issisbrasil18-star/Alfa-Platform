# Contratos versionados

Única fronteira entre QSX-AOS Core e o ZeusTrade (Projeto 2), e entre os
componentes internos do Trading Plane. Atualizar a interface não pode
quebrar o motor: mudanças incompatíveis exigem uma nova versão
(`signal.v2`) publicada junto da v1 até a migração terminar.

## O fluxo (nenhuma etapa pode ser pulada)

```
signal.v1 ──► alpha.v1 ──► portfolio.v1 ──► risk.v1 ──► execution.v1
                                                        │
                              event.v1 (Event Store) ◄───┘
```

| Contrato | O que é | Regra-chave |
|---|---|---|
| `signal.v1` | Sinal consolidado de estratégia | **Decisão única do swarm** — um sinal por instrumento/instante |
| `alpha.v1` | Alpha validado com passport | Sem passport, não opera |
| `portfolio.v1` | Proposta do Portfolio Brain | Referencia o `risk_snapshot_id` real |
| `risk.v1` | RiskSnapshot **medido** + RiskDecision | Nenhuma decisão sem snapshot real; veredito determinístico |
| `execution.v1` | Intent + Result | Intent só existe com `decision_id` aprovada; result fecha com reconciliation |
| `event.v1` | Envelope do Event Store | Hash chain + seq; única verdade histórica |

Regras de lineage: todo `signal.v1` carrega `lineage` (strategy/alpha);
todo `execution.v1` carrega `signal_id → decision_id → intent_id`. Isso
corrige, na raiz, o problema de lineage Alpha/Signal/Order.
