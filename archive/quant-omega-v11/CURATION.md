# Curadoria — Quant Omega v11.0 (06/10/2026)

Documento de status recebido em anexo, NÃO faz parte do Alfa-Platform e
não tem código/repo verificável. Preservado aqui por histórico.

## Veredito: NÃO é production-ready pelos nossos padrões

| Alegação | Conflito com o ecossistema |
|---|---|
| "IA para cálculo automático de stop-loss e alavancagem" | Viola o princípio central: IA gera oportunidades; risco é determinístico e humano-auditável (Risk Governor). Alavancagem decidida por IA é exatamente o que G3/G6 proíbem |
| "Integração Binance Futures" | Binance responde 451 do Brasil (validado 02/10/2026); Futures = alavancagem, fora do escopo spot do plano P0 |
| Chaves `BINANCE_API_KEY/SECRET` no app Next.js (env do frontend) | Viola "nenhum segredo/ lógica financeira em camadas de interface"; nossas chaves vivem só no vault do core |
| "PRODUCTION READY" sem track record | Nenhum dos 10 gates de LIVE_READINESS foi demonstrado; track record 90d é inexistente; testes Vitest de UI não validam execução |
| OAuth Google/GitHub no app de trading | Autenticação pertence ao P2 ZeusTrade, nunca acoplada à execução |

## O que vale deste documento (backlog, não código)

- **P2 ZeusTrade (interface):** screener de criptomoedas; detecção de
  reversão em múltiplos ativos; histórico visual com gráficos; alertas
- **Research (atrás de gates):** backtesting com janelas maiores;
  ML/LSTM somente como gerador de oportunidades com Alpha Passport
  (nunca na decisão de risco)
- Padrões de vela (5) e indicadores (6): já cobertos pelo TriBot
  (EMA21, RSI14, ADX) + RC 1.6 MARKET

## Decisão

Arquivado como referência. Nada entra no core. As ideias de interface
vão para o backlog do P2; as de ML, para research atrás dos gates
STRATEGY-01+.
