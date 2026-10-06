# Roadmap P1 — Nível Institucional (pós-P0)

Origem: "Roadmap de Nível Máximo — Fundo Quantitativo Institucional"
(ref. 26/08/2026, anexado 06/10/2026) + "Simulador de Trading
Quantitativo Profissional" (anexado 06/10/2026). Ambos são documentos
sem código anexado — curadoria abaixo cruza cada entregável com o que
já existe no Alfa-Platform para separar backlog real de sobreposição.

**Sequenciamento:** este roadmap só começa depois que o P0 fechar
(`docs/P0_CLOSURE_PLAN.md`). Gates antes de funcionalidades é a regra
já em vigor; aqui ela se aplica de novo, numa escala maior.

## Mapa gate a gate (G0–G4 do roadmap institucional)

| Gate do roadmap | O que já cobrimos | O que falta (backlog real) |
|---|---|---|
| **G0 — Dados confiáveis** | Candle só fechado (Coinbase/OKX), cache TTL, fail-closed por fonte | Contrato de dados por fonte, catálogo de datasets, lineage explícito evento→ordem (hoje só via `correlation_id` no EventStore, sem catálogo nomeado), validação de lacuna/duplicidade/atraso |
| **G1 — Modelo validado (SHADOW)** | Alpha Passport v2 (9 gates), `AlphaRegistry` com lifecycle RESEARCH/PAPER_ACTIVE | Backtests purgados e walk-forward, controle de leakage automatizado, Monte Carlo, stress por regime, **dossiê formal de promoção** (página/registro com responsável, data de expiração da aprovação) |
| **G2 — Modelo ativo em paper** | Risk Governor com veto final, `LiveRiskLimits` (ordem/posição/global/BRL) | Parecer de risco versionado por mudança de limite (hoje a mudança é código+teste, não um registro de aprovação humana separado) |
| **G3 — Operação institucional em paper** | EventStore com cadeia hash, `audit/verify`, reconciliação com halt (P0-06), kill switch auditável | Runbooks escritos, **laboratório de incidentes** (cenários controlados: atraso de feed, dados duplicados, degradação de modelo, erro de persistência — hoje só kill switch e halt têm teste; falta o catálogo de cenários com resultado esperado documentado) |
| **G4 — Avaliação futura de escopo** | — | Fora de escopo por definição do próprio roadmap; não ativar |

## Os 3 incrementos citados no roadmap — avaliação

1. **Replay de decisão + exportação de auditoria (CSV/JSON assinada)**
   Hoje: `/v1/events/{correlation_id}` já devolve a cadeia completa de um
   `correlation_id`, e `/v1/audit/verify` confirma a integridade. Falta:
   reconstrução nomeada (Market Data → Features → Signal → Risk → Fill)
   numa única visão e exportação assinada. **Backlog real, útil** —
   fortalece G7/G10 dos nossos próprios gates.

2. **Dossiê de promoção de modelo (SHADOW → ACTIVE)**
   Hoje: a promoção é decidida por código (`can_be_paper_active`,
   9 gates do Passport) — determinística, mas sem registro de "quem
   aprovou, com qual evidência, até quando". **Backlog real** — mas só
   relevante quando houver mais de um alpha concorrendo (hoje só
   `tribot.confluence.v1` está registrado).

3. **Laboratório de incidentes**
   Hoje: kill switch, halt por reconciliação e fail-closed têm teste
   unitário (suíte G0 T7/T8). Falta o catálogo formal de cenários
   (atraso de feed, duplicidade, degradação de modelo) com resultado
   esperado documentado e exercitável sob demanda. **Backlog real**,
   natural extensão da suíte G0.

## Simulador de microestrutura — comparação com `execution/paper/simulator.py`

O documento anexado descreve módulos separados (`queue_model.py`,
`fill_engine.py`, `maker_taker_model.py`, `impact_model.py`,
`latency_engine.py`, `orderbook_engine.py`, `portfolio_engine.py`,
`backtest_core.py`, `microstructure_strategy.py`). Nenhum código foi
anexado — é descrição, não pacote.

Nosso `ExecutionSimulator` (herdado do RC 0.7/1.0, consolidado num único
módulo) já cobre: livro L2 determinístico semeado do candle, partial
fills por nível de preço, maker/taker fee diferenciada, impact bps por
`sqrt(qty/depth)`, latência determinística (uma amostra por ordem).

**Gap real identificado:** o preenchimento maker hoje verifica apenas
se o preço é alcançável (`reachable`), não a posição na fila (FIFO) —
ou seja, assume prioridade total no nível de preço, sem concorrência de
outras ordens. Para spot em paper isso é aceitável (não é HFT); se o
projeto algum dia for a microestrutura mais fina, modelar fila FIFO
explícita é o item de backlog correspondente a `queue_model.py`.
**Não é P0, não é P1 — fica registrado como ideia de research futuro.**

## Decisão

Nenhum código muda agora. Este arquivo registra o backlog institucional
pós-P0, para retomar quando `docs/P0_CLOSURE_PLAN.md` fechar (todos os
gates G1–G10 em PASS calculado) e o track record de 90 dias avançar.
