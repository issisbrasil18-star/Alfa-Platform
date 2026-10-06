# Alfa-Platform

Aplicação consolidada do ecossistema de trading — **PAPER_ONLY / RESEARCH**. Roda o pipeline completo ponta a ponta em simulação: dados de mercado públicos → sinal por confluência → QuantEngine governado → RiskGovernor → ExecutionSimulator → EventStore/StateEngine → dashboard.

> **Status real:** este repositório NÃO opera em conta real. Não existe cliente de exchange autenticado, rota de ordem real ou modo live nesta release. Antes de qualquer uso com capital real, TODOS os gates de `docs/LIVE_READINESS.md` devem ser aprovados e auditados. Hoje, nenhum está aprovado.

## O que existe (verificado, com testes)

| Componente | Caminho | Testes |
|---|---|---|
| QSX-AOS Core (soberano: risco, execução paper + live hard-gated, ExecutionAuthorization P0-01, Exit Engine formal P0-03, governança, event store, state engine, contratos) | `modules/qsx-aos/` | 203 |
| Saúde de mercado RC 1.6 (latência de tick, profundidade/imbalance/spread do livro, `MARKET_HEALTH_CHECK` idempotente no EventStore) | `modules/qsx-aos/market/`, `observability/health_monitor.py` | 15 |
| Serviço de dados de mercado (klines públicos Binance **ou Coinbase**, só candle fechado, cache 60s, fail-closed; `MARKET_DATA_SOURCE` — no BR use coinbase) | `backend/services/market/` | 20 (junto com sinais) |
| Gerador de sinal por confluência (EMA21 + RSI14 + regime ADX) **com saídas: stop 2% > realize 4% > quebra de tendência; venda fecha posição inteira** | `backend/services/signals/` | idem |
| API backend versionada `/v1` (health, paper/run com round-trips buy → exit → re-entry, state, events, audit) | `backend/api/` | 9 |
| Dashboard web (pipeline, posições, eventos, auditoria, disparo de ciclo paper) | `frontend/dashboard/` | 4 |
| Dashboards legados Zeus / Alfa Ômega (curadoria: ideia de portfólio+alertas no backlog do P2; código arquivado sem mescla) | `archive/legacy-dashboards/` | — |
| Docker (api + dashboard + **cycler 24/7**, bind 127.0.0.1) e quickstart local | `docker/`, `docker-compose.yml`, `run-local.sh` | build não validado neste ambiente |

## Estado da unificação (03/10/2026)

Todos os projetos do ecossistema foram consolidados neste repositório:

| Repo | Status |
|---|---|
| **Alfa-Platform** (este) | Projeto único: core soberano + serviços + API + dashboard + live hard-gated |
| qsx-aos-core | Arquivado — snapshot antigo do core, superseded por `modules/qsx-aos` (124 testes) |
| Agente-Zeus | Arquivado — dashboard CoinGecko de portfólio; melhor ideia (carteira + alertas) no backlog do P2, código em `archive/legacy-dashboards/` |
| Agente-Alfa-omega | Arquivado — código idêntico ao Agente-Zeus |

Curadoria aplicada: nenhum indicador dos legados supera EMA21/RSI14/ADX/OBV
+ regime do core; código inferior não foi mesclado na autoridade (ver
`archive/legacy-dashboards/CURATION.md`).

## Como rodar

```bash
# Docker (build não validado neste ambiente de desenvolvimento)
docker compose up --build
# dashboard: http://127.0.0.1:5000  |  api: http://127.0.0.1:8000/v1/health

# Sem Docker
./run-local.sh          # venv + testes + instruções
uvicorn backend.api.app:app --port 8000   # terminal 1
cd frontend/dashboard && python app.py     # terminal 2
```

A API e o dashboard bindam apenas em localhost: **não há camada de autenticação** nesta release.

## Fluxo do pipeline

```
Dashboard ──POST /v1/paper/run──▶ API /v1
                                   │
                MarketDataService ──┘ (Binance pública, candle fechado)
                                   ▼
              ConfluenceSignalGenerator (EMA/RSI/regime, determinístico)
                                   ▼
   QuantEngine: candle fechado → passport VALIDATED → PortfolioBrain
                → RiskGovernor (veto final) → ExecutionSimulator (L2 simulado)
                → EventStore (hash chain) → StateEngine (projeção)
```

Toda autoridade vive em `modules/qsx-aos`. Os adapters em `backend/{risk,governance,execution}` são delegação pura, sem lógica.

## Testes

```bash
cd modules/qsx-aos && python3 -m pytest -q tests        # 203 (G0, market health, exit engine, reconcile_all, ops_status, gate_evidence, audit_check, restart_drill)
python3 -m pytest backend/services/tests -q              # 9
python3 -m pytest backend/api/tests -q                   # 7
python3 -m pytest frontend/dashboard/tests -q            # 4
```

## O que NÃO existe (não finja que existe)

- **Tucatreder**: fonte nunca fornecida; o dashboard atual é uma interface substituta, não é o Tucatreder.
- **`modules/alfa-mega/`**: sem código-fonte; o repositório original era vazio (foi renomeado para este).
- **PostgreSQL**: não implementado; o EventStore usa SQLite (WAL + synchronous FULL). Migração documentada como próximo passo.
- **Autenticação/RBAC**: não implementada — por isso bind só em localhost.
- **Live trading**: não implementado e bloqueado por design (`live_trading_enabled` hard-disabled; bypass levanta erro). Ver `docs/LIVE_READINESS.md`.

## Caminho para conta real

Código de execução live agora EXISTE no core, mas continua **desativado e não aprovado**:

- `modules/qsx-aos/execution/live/` — conectores Binance Spot (HMAC, testnet primeiro) e **OKX v5 (HMAC+passphrase, ambiente DEMO — acessível do Brasil, `x-simulated-trading: 1`)** com a mesma interface; `ALFA_EXCHANGE` seleciona (default binance; inválido = fail-closed). Gateway com defesa em profundidade (ativação tripla, kill switch, hard limits, idempotência, reconciliação com halt automático) e kill switch auditável
- `modules/qsx-aos/risk/live_limits.py` — hard limits live (notional por ordem/global/posição, stop diário, rate), fail-closed, aplicados no core
- `scripts/activate_live.py` — ativação humana explícita e auditável (rascunho revisável)
- `scripts/kill_switch.py` — CLI de emergência (status/engage/release)
- `scripts/paper_cycler.py` — roda ciclos paper em intervalo fixo construindo o track record (os 90 dias do Gate 1 começam quando você o deixa rodando)
- `scripts/testnet_check.py` — verifica ping, drift de relógio e (opcional) assinatura contra a testnet da Binance
- `modules/qsx-aos/observability/track_record.py` — relatório honesto do track record (marca PENDENTE o que os dados ainda não sustentam)

Fluxo recomendado para chegar lá, em ordem: 1) rodar `paper_cycler.py` por 90 dias com métricas completas (requer lógica de saída/vendas no alpha, hoje buy-only); 2) validar o conector no TESTNET da Binance com chaves de testnet; 3) exercitar o kill switch; 4) revisar limites; 5) só então ativar com micro-capital. Detalhes e status por gate em `docs/LIVE_READINESS.md`.

Nenhum atalho: os 10 gates de `docs/LIVE_READINESS.md` (track record paper ≥ 90 dias, conector live com reconciliação, limites de risco no core, kill switch testado, segredos em vault, observabilidade com alertas, runbook, conformidade legal, ativação humana explícita e capital incremental) devem ser aprovados um a um antes de qualquer capital real entrar em jogo.
