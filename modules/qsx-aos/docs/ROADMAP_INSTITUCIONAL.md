---
title: Roadmap de Nível Máximo — Fundo Quantitativo Institucional
referencia: 2026-08-26
---

# Roadmap de Nível Máximo — Fundo Quantitativo Institucional

**Premissa operacional (inviolável):** o QSX-AOS permanece exclusivamente em
**paper trading** — sem corretora conectada, credenciais de execução ou
capital real. Qualquer mudança de escopo é avaliada só no Gate G4, fora do
escopo atual.

**Objetivo:** não é acrescentar telas ou sinais. É tornar a operação
**reprodutível, governável, auditável e testada sob falha** — toda decisão
reconstruível do dado de entrada ao resultado simulado.

## Roadmap priorizado

| # | Frente | Entregáveis de nível máximo | Gate objetivo de passagem |
|---|---|---|---|
| 1 | **Dados e reprodutibilidade** | Contratos de dados por fonte; carimbo temporal unificado; validações de lacuna/duplicidade/atraso; catálogo de datasets; linhagem do evento até a ordem simulada | Todo sinal e ordem simulada apontam para versão de dado, timestamp de recebimento e conjunto de features reproduzível |
| 2 | **Pesquisa e validação de modelos** | Backtests purgados e walk-forward; controles de leakage; custos/slippage/capacidade modelados; Monte Carlo; stress por regimes; dossiê de promoção de modelo | Modelo só muda de `SHADOW` para `ACTIVE` após aprovação formal de hipóteses, testes fora da amostra e análise de estabilidade |
| 3 | **Risk Governor independente** | Limites por ordem/posição/ativo/estratégia/perda diária; concentração; kill switch em camadas; aprovação humana para mudança de limite; política de exceções | Toda ordem passa pelo Risk Governor; nenhum fluxo contorna veto, kill switch ou trilha de decisão |
| 4 | **Paper execution realista** | Livro determinístico; latência e slippage parametrizados; taxas; rejeições e preenchimentos parciais simulados; reconciliação de posição e P&L; replay ponta a ponta | Posições, P&L e eventos reconciliáveis contra o log de execução em cenários normais e de falha |
| 5 | **Auditoria, segurança e resiliência** | Eventos imutáveis; exportação de evidências; retenção e buscas; controle de acesso por função; backups e restauração testada; trilha de mudanças de configuração | Um auditor interno reconstrói qualquer decisão; restauração testada recupera dados/config dentro do RTO/RPO definido |
| 6 | **Operação institucional** | Runbooks; alertas de saúde; classificação de incidentes; simulações de falha; RACI entre pesquisa/risco/operações/segurança; comitê de mudança de modelo | Exercícios de incidente confirmam pausar/investigar/reverter/comunicar sem depender de memória individual |

## Sequência recomendada

- **Dias 1–30 — fundação verificável.** Catálogo de dados, identificador único
  de execução, replay de uma ordem simulada. Em paralelo, formalizar o dossiê
  de modelo (hipótese, universo, features, janela de validação, custos
  assumidos, limites de uso, critério de retirada). Resultado esperado:
  selecionar qualquer ordem no dashboard e explicar de onde veio, quais regras
  foram aplicadas e qual versão de modelo a produziu.
- **Dias 31–60 — validação adversarial.** Elevar o Research Engine: testes
  walk-forward, verificação automática de leakage, stress por regime, análise
  de sensibilidade a custos/slippage. Risk Governor recebe limites por
  estratégia/ativo/concentração com aprovação registrada. `SHADOW` é o padrão
  para toda mudança de modelo/feature.
- **Dias 61–90 — ensaio operacional institucional.** Sessões de paper trading
  com runbooks e incidentes simulados (atraso de feed, dados duplicados,
  volatilidade extrema, falha de cálculo de feature, degradação de modelo,
  erro de persistência). Objetivo: comprovar que o sistema veta, pausa,
  registra, recupera e reconcilia — não aumentar volume de ordens. Ao final:
  pacote de prontidão com evidências, exceções abertas e responsáveis.

## Gates de governança

| Gate | Decisão | Evidência mínima |
|---|---|---|
| **G0 — Dados confiáveis** | Autorizar pesquisa reprodutível | Contratos de dados, métricas de qualidade, replay de eventos |
| **G1 — Modelo validado** | Autorizar modelo em `SHADOW` | Dossiê de validação, testes fora da amostra, custos e stress |
| **G2 — Modelo ativo em paper** | Autorizar participação no fluxo simulado | Parecer de risco, limites configurados, monitoramento, plano de reversão |
| **G3 — Operação institucional em paper** | Autorizar execução contínua simulada | Runbooks exercitados, auditoria íntegra, reconciliação, testes de recuperação |
| **G4 — Avaliação futura de escopo** | Avaliar qualquer alteração de escopo (ex.: capital real) | Aprovações independentes de risco, jurídico, compliance, segurança e operações — **fora do escopo atual** |

## Próximos três incrementos (ordem de execução)

1. **Replay de decisão e exportação de auditoria** — abrir um evento e
   reconstituir Market Data → Features → Signal → decisão de risco →
   preenchimento simulado, com exportação CSV/JSON assinada logicamente.
2. **Dossiê de promoção de modelo** — página de aprovação para mover um
   modelo de `SHADOW` para `ACTIVE`, exigindo métricas de validação,
   responsável, parecer de risco e data de expiração da aprovação.
3. **Laboratório de incidentes** — cenários controlados de falha de feed,
   veto por limite, kill switch e divergência de P&L, cada um com resultado
   esperado e evidência de auditoria.

## Critério de sucesso

> O nível máximo em paper trading é atingido quando o sistema não depende de
> confiança implícita: cada dado, modelo, limite, exceção e resultado
> simulado é versionado, testável, atribuível a um responsável e recuperável
> após falha.

## Como isso se encaixa no QSX-AOS Core

Este roteiro é ortogonal à fusão dos RCs — não exige os pacotes RC 0.1/1.0/1.4
para começar. Ele define **como** o Core deve se comportar, não de qual
release parte:

- `alpha/lifecycle` e `alpha/champion_challenger` implementam os estados
  `SHADOW` / `ACTIVE` e o dossiê de promoção (Gate G1/G2)
- `risk/governor` + `governance/circuit_breaker` implementam os limites em
  camadas e o kill switch (Gate G0 exige que nenhuma ordem contorne o veto)
- `execution/paper` implementa o livro determinístico, latência/slippage e
  reconciliação (Gate G3)
- `core/event_store` + `core/replay` implementam os eventos imutáveis e o
  replay ponta a ponta (Gate G0 e G3, e o Incremento 1 acima)
- `observability/` + `governance/policies` implementam runbooks, RACI e
  comitê de mudança de modelo (Frente 6)

O contrato `risk.v1` já exige RiskSnapshot real e `signal.v1`/`execution.v1`
já exigem lineage ponta a ponta — pré-requisitos deste roteiro que já estavam
nas regras da Fase 2.

**Premissa preservada:** todo trabalho abaixo continua em paper trading, sem
corretora, credenciais de execução ou capital real conectados.
