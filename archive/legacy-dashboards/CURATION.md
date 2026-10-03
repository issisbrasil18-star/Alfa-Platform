# Curadoria da unificação (03/10/2026)

## Origem
- `Agente-Zeus` e `Agente-Alfa-omega` (GitHub) continham o MESMO app:
  dashboard Flask + SQLite de portfólio CoinGecko (top 20 moedas, alertas
  de preço, sentimento por amplitude 24h, histórico de preços).
- `qsx-aos-core` (GitHub) era snapshot antigo (21/09) do core — já
  superseded por `modules/qsx-aos` (mais arquivos, 124 testes).

## Decisão de curadoria
NÃO mesclado no pipeline. Motivo: sem indicadores quantitativos (nem
EMA/RSI/ADX), sem estratégia, sem qualquer lógica auditável; o
"sentimento" é amplitude de variação 24h das top 20 — muito fraco
frente ao regime ADX do core. Mesclar código inferior na autoridade
seria dívida, não valor.

## O que foi resgatado
- A IDEIA de painel de portfólio com alertas → backlog do P2
  (ZeusTrade / interface), como visão de "carteira observada" sobre a
  API /v1 — nunca como camada de decisão.
- Este arquivo como referência: `portfolio_dashboard.py`.

## Repos legados
Agente-Zeus, Agente-Alfa-omega e qsx-aos-core foram marcados como
arquivados no GitHub com README apontando para o projeto unificado
`Alfa-Platform` (privado). Reversível via API do GitHub.
