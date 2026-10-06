# Plano de Fechamento P0 — Alfa-Platform

> **Como este plano nasceu:** auditoria arquitetural externa (04/10/2026) com acesso
> bloqueado ao repo (404). Este documento corrige a auditoria contra o código real:
> itens que a auditoria marcou como faltantes e JÁ EXISTEM com teste ficam como
> **VERIFICADO** (falta só gerar evidência formal); o que falta de verdade fica como
> **IMPLEMENTAR**. Nenhuma numeração nova de gates — vale a matriz dos 10 gates do
> `docs/LIVE_READINESS.md`.

Princípio inalterado: **IA sugere. Risk Governor autoriza. Executor executa.**
Nenhuma tela, IA ou estratégia fala com a exchange. `ALFA_LIVE_ENABLED` segue
fail-closed até o fechamento de todos os P0.

---

## Estado real vs. auditoria (correções)

| Item da auditoria | Estado real (verificado em código + testes) |
|---|---|
| "Reconciliação 🔴" | **EXISTS** — `gateway.reconcile()` compara ordem local vs exchange, mismatch → halt automático, órfã rejeitada (`test_gateway.py::test_reconcile_ok_and_mismatch_halts`, `...rejects_orphan_exchange_order`) |
| "Kill switch 🟡 precisa exercício" | **EXISTS** — `kill_switch.py` auditável (arquivo ilegível = halted), CLI `scripts/kill_switch.py`, fail-closed testado. Falta só o exercício operacional documentado |
| "Idempotência 🟢" | **EXISTS** — EventStore SQLite WAL+FULL com cadeia hash, `correlation_id`, `client_order_id`, replay seguro (`test_event_store.py`) |
| "Fronteira BRL 🔴/🟡" | **EXISTS** — `risk/live_limits.py`: sem cotação fresca = veto (`BRL` fail-closed, testado) |
| "Exit Engine 🟡" | **PARCIAL** — `build_exit` determinístico (stop 2% > take 4% > tendência) com `exit_reason` auditável e venda fechando posição inteira. Faltam estados formais e reasons extras (MANUAL_EXIT, KILL_SWITCH, BROKER_REJECT, MAX_HOLDING_TIME) |
| "OKX precisa integração" | **EXISTS (04/10/2026, commit `ad8d9528`)** — `execution/live/okx.py` adapter com a MESMA interface do Binance, DEMO padrão, `ALFA_EXCHANGE` no gateway, testnet_check OKX verificado ao vivo do BR |
| "G0 não existe" | **FALTA DE VERDADE** — os blocos existem isolados; a suíte de integração G0 ponta a ponta não existe |
| "ExecutionAuthorization" | **FALTA DE VERDADE** — hoje o gateway valida limites inline no `submit`; não existe objeto de autorização assinado, expirável e ligado a signal_id/risk_decision_id |
| "PostgreSQL" | **DECISÃO**, não implementação cega — ver P0-08 |

---

## Itens P0

Legenda de status: ✅ VERIFICADO (código + teste) · 🟡 PARCIAL · 🔴 IMPLEMENTAR · 👤 OWNER (ato humano)

### P0-01 · ExecutionAuthorization (assinada, expirável, vinculada) — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Objeto assinado (HMAC) vinculando `correlation_id`, `signal_id`, `risk_decision_id`, símbolo, lado, quantidade, limite de preço, `expires_at`, modo (PAPER/DEMO/LIVE), versão do sistema e hash da decisão. O executor SÓ executa com autorização válida — chamada direta sem ela = `EXECUTION_AUTH_REQUIRED`. Expirada/adulterada/modo errado = rejeitada e auditada. |
| Arquivo | `execution/live/authorization.py` ✅ + `gateway.py` ✅ (verifica antes de qualquer ação; rejeição auditada como `LIVE_AUTH_REJECTED`; `ALFA_AUTH_SIGNING_KEY` obrigatória no build) |
| Interface | `ExecutionAuthorization.issue(...) -> token`, `ExecutionAuthorization.verify(token) -> decision \| raise` |
| Teste | `tests/test_authorization.py` (9) + `test_gateway.py` (4 novos): expirada/tamper/qty divergente/modo errado→rejeita; sem token→`EXECUTION_AUTH_REQUIRED` + evento auditado; build sem chave de assinatura→`LiveNotActivated` |
| Evidência | JSON de execução do teste + evento `auth_verified` no EventStore |
| PASS | ✅ ALCANÇADO (147 testes core): executor levanta `EXECUTION_AUTH_REQUIRED` para QUALQUER ordem sem token válido; token liga a signal_id/risk_decision_id via `decision_hash`; expiração TTL 60s |
| Gate | G3 (isola execução) + G9 |

### P0-02 · Suíte G0 — integração ponta a ponta — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Testes de integração do caminho completo (API → signals → risk → execution → position → exit → P&L → audit → track record) com a matriz da auditoria: T1 `DIRECT_EXECUTION_FORBIDDEN` (nenhuma rota que pule o governor), T2 candle aberto→rejeita, T3 `EXIT_PLAN_REQUIRED`, T4 mesmo correlation_id = 1 signal/1 ordem/1 posição, T5 >R$250 ordem e >R$1.000 global bloqueados, T6 `BRL_FX_QUOTE_REQUIRED`/`STALE`, T7 `KILL_SWITCH_ACTIVE` bloqueia, T8 exchange fora → fail-closed + halt. |
| Arquivo | `modules/qsx-aos/tests/g0/test_g0.py` ✅ — T1–T8 num único run determinístico (sem chaves de exchange); round-trip completo entrada→hold→saída→replay |
| Interface | `pytest tests/g0/ -q` verde |
| Teste | A própria suíte é o teste |
| Evidência | Saída do run armazenada em `docs/gates/evidence/g0.json` |
| PASS | ✅ ALCANÇADO (8/8 verdes; core total 155). `EXIT_PLAN_REQUIRED` agora é código real no gerador (entrada sem stop/take configurado nunca emite sinal) |
| Gate | Todos (é a prova de integração) |

### P0-03 · Exit Engine — máquina de estados formal — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Estados `SIGNAL → ENTRY_PENDING → OPEN → EXIT_TRIGGERED → EXIT_PENDING → CLOSED → PNL_FINAL` com reasons: `STOP_LOSS`, `TAKE_PROFIT`, `INVALIDATION` (tendência), `MAX_HOLDING_TIME`, `MANUAL_EXIT`, `KILL_SWITCH`, `RISK_REDUCTION`, `BROKER_REJECT`. Base determinística já existe (`build_exit`); formalizar transições e reasons. |
| Arquivo | `modules/qsx-aos/core/exit_engine.py` (estados/transições/reasons) ✅ + `confluence.py` (MAX_HOLDING_TIME, reason canônico) + `backend/api/app.py` (transições no ciclo, round_trip até PNL_FINAL) |
| Interface | Evento de saída carrega `exit_state` + `exit_reason` do enum |
| Teste | Extensão de `test_signals` + `test_state_engine`: toda transição inválida rejeitada |
| Evidência | ✅ round-trip completo testado: entrada → hold → saída → `round_trip.exit_state == PNL_FINAL` com `pnl_per_unit` determinístico (backend/api/tests) |
| PASS | ✅ ALCANÇADO: enum fechado (8 reasons), toda transição inválida rejeitada (12 testes core), reason fora do enum = fail-closed, BROKER_REJECT devolve o ciclo a OPEN para reavaliação |
| Gate | G1 (round-trips auditáveis) |

### P0-04 · Idempotência comprovada — ✅ (falta evidência formal)

| Campo | Valor |
|---|---|
| Item | Já implementado: cadeia hash, `correlation_id`, replay seguro, `client_order_id` → reenvio não duplica. |
| Arquivo | `core/event_store/event_store.py`, `gateway.py` |
| Teste | `test_event_store.py`, `test_gateway.py::test_place_happy_path_and_idempotent_resubmit` |
| Evidência | Run de replay (mesma vela reprocessada) com contagem de ordens inalterada → `docs/gates/evidence/idempotency.json` |
| PASS | Replay N vezes → exatamente 1 ordem, 1 posição |
| Gate | G4 |

### P0-05 · Kill switch comprovado — ✅ código, 👤 exercício

| Campo | Valor |
|---|---|
| Item | Código e CLI prontos e testados. Falta o exercício operacional documentado: engajar durante ciclo ativo, verificar zero ordens novas, cancelar abertas, registrar no EventStore, liberar. |
| Arquivo | `execution/live/kill_switch.py`, `scripts/kill_switch.py` |
| Teste | `test_kill_switch.py` |
| Evidência | Log do exercício com data/hora e assinatura do operador → `docs/gates/evidence/kill_switch_drill.md` |
| PASS | Drill executado com cancelamento < 1s e zero ordens pós-halt |
| Gate | G4 (nosso LIVE_READINESS) |

### P0-06 · Reconciliação contínua — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Comparação local vs exchange existe (ordem a ordem, com halt em mismatch). Falta: loop contínuo na operação live + reconciliação no startup (após restart) cobrindo saldo, posição, ordens abertas, fees. |
| Arquivo | ✅ `gateway.reconcile_all()` (startup + total, órfãs via list_open_orders quando o conector expõe) + `scripts/reconcile_loop.py` (loop contínuo com JSONL; halted = exit 2) |
| Interface | `reconcile(symbol, client_order_id)` (existe) + `reconcile_all()` no startup |
| Teste | Extensão `test_gateway.py`: startup com ordem remota órfã → halt antes de qualquer nova ordem |
| Evidência | Relatório de reconciliação de um dia de demo no OKX |
| PASS | ✅ ALCANÇADO em teste: órfã remota no startup → KILL_SWITCH_ENGAGED + LIVE_ORPHAN_ORDER_DETECTED antes de qualquer nova ordem; mismatch REJECTED → halt auditado; relatório determinístico {checked, mismatches, halted, details} |
| Gate | G2/G8 (nosso: Gate 2) |

### P0-07 · Observabilidade operacional — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Painel de operação (não dashboard bonito): modo, health, uptime, kill switch, status de gates, fonte/latência/frescura do mercado, exposição por ordem e global, ordens submetidas/preenchidas/rejeitadas, posições, reconciliação, ALERTAS. |
| Arquivo | ✅ `modules/qsx-aos/observability/ops_status.py` + endpoint `/v1/ops` (snapshot: modo, health/chain, uptime, kill switch, mercado fonte/frescura, contadores de ordens, posições, exposição, reconciliação, ALERTAS) |
| Interface | `ops_status.snapshot() -> dict` determinístico |
| Teste | `test_ops_status.py`: cada campo presente; kill engajado aparece como ALERTA |
| Evidência | Snapshot de um ciclo real de cycler |
| PASS | ✅ ALCANÇADO: 6 testes (kill engajado, mercado velho/vazio, mismatch de reconciliação, órfã, cadeia quebrada, contadores) + snapshot real do cycler em sandbox exibindo MARKET_NO_DATA antes do 1º fetch e zero alertas depois |
| Gate | G10 (operação) |

### P0-08 · Banco de produção — PostgreSQL — 🔴 decisão condicional

| Campo | Valor |
|---|---|
| Item | Para 1 ativo, 1 worker, capital baixo: SQLite WAL + synchronous FULL (atual) é defensável e auditado em cadeia. PostgreSQL vira obrigatório com múltiplos workers, concorrência de escrita ou multi-estratégia. **Não migrar por moda antes do track record; migrar antes da conta real multi-worker.** |
| Arquivo | `core/event_store/` (interface preservada; backend trocável) |
| Teste | Suíte de testes do EventStore rodando contra os dois backends |
| PASS | Mesmos testes verdes nos dois backends + plano de migração documentado |
| Gate | G10 |

### P0-09 · OKX demo validado — ✅ código, 👤 chaves

| Campo | Valor |
|---|---|
| Item | Conector implementado e testado (9 testes); testnet_check OKX verde ao vivo do BR (ping 200, drift ~54ms). Falta: owner cria conta demo OKX + chaves e roda `--account`. |
| Arquivo | `execution/live/okx.py`, `scripts/testnet_check.py` |
| Evidência | Saída do `testnet_check.py --exchange okx --account` com saldo demo listado |
| PASS | Assinatura validada + ordem demo mínima executada e reconciliada |
| Gate | Gate 2 |

### P0-10 · Auditoria completa — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Cadeia hash do EventStore + `chain_ok` na API existem. Falta: verificação de auditoria como ROTINA (não só endpoint) e exportação assinada periódica. |
| Arquivo | ✅ `modules/qsx-aos/observability/audit_check.py` (rotina: cadeia + lineage por tipo de evento + exits com reason + fills completos; FAIL emite AUDIT_ALERT no próprio store, que vira ALERTA no /v1/ops) + `scripts/audit_loop.py` (loop contínuo, JSONL, FAIL = exit 2; store adulterado = detectado na carga, <1 ciclo) |
| PASS | ✅ ALCANÇADO em teste: adulteração SQLite → recusa na carga (<1 ciclo); lineage/saída/fill incompletos → AUDIT_ALERT auditável + ALERTA no /v1/ops |
| Gate | G9 |

### P0-11 · Recuperação após restart — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Core tem recovery/snapshots/checkpoints do EventStore e State Engine (testados). Falta o DRILL: matar o processo live no meio de um ciclo, reiniciar, provar reconstrução do estado pendente sem ordem duplicada. |
| Evidência | ✅ `docs/gates/evidence/restart_drill.md` gerado por `scripts/restart_drill.py`: SIGKILL REAL no meio do ciclo (worker com 200 fills), WAL recupera, cadeia íntegra (23 eventos), estado reconstruído, replay sem duplicação, resubmit = already_placed, reconcile_all limpo |
| PASS | ✅ ALCANÇADO (6/6 checks do drill; veredito PASS no artefato) |
| Gate | Gate 2 |

### P0-12 · Gates com evidência objetiva — ✅ IMPLEMENTADO (06/10/2026)

| Campo | Valor |
|---|---|
| Item | Nenhum gate é marcado PASS à mão. Cada gate ganha um gerador de evidência que inspeciona o sistema e emite `docs/gates/evidence/<gate>.json` com veredito calculado. |
| Arquivo | ✅ `scripts/gate_evidence.py` (G1-G10; calcula cada veredito na execução e emite `docs/gates/evidence/<gate>.json`) |
| PASS | ✅ `--all` emite veredito por gate; PASS só com todos os checks verdes. Estado atual calculado: G3-G10 PASS; G1 FAIL (aguarda 90 dias de cycler); G2 FAIL (aguarda chaves demo OKX do owner) |
| Gate | Todos |

### P0-13 · Track record 90 dias — 🟡 (ferramenta pronta, relógio parado)

| Campo | Valor |
|---|---|
| Item | `paper_cycler` + `track_record.py` prontos e honestos (`gate1_passed: false` até 90 dias, Sharpe ≥ 1,5, Sortino ≥ 2,0, DD < 10%, zero corrupção). O relógio só corre com o cycler ligado na máquina do owner. |
| Ação owner | `MARKET_DATA_SOURCE=coinbase docker compose up -d api dashboard cycler` |
| PASS | `track_record.py` reporta `gate1_passed: true` com dados reais |
| Gate | Gate 1 |

### P0-14 · Credenciais protegidas — 🟡

| Campo | Valor |
|---|---|
| Item | Hoje: só env/vault de ambiente, `.env` no `.gitignore`, `.env.example` sem chaves — correto para paper/demo. Para conta real: secret manager da infra ( nunca `.env` versionado), rotação documentada. |
| PASS | Nenhuma chave em arquivo versionado (scan) + vault definido no host de operação |
| Gate | Gate 5 |

### P0-15 · Ativação humana final — ✅ (mudança nenhuma)

| Campo | Valor |
|---|---|
| Item | Triplo já exigido: `ALFA_LIVE_ENABLED=1` + `live_activation.json` assinado pelo humano + chaves no vault. `scripts/activate_live.py` escreve rascunho auditável. Só executa na conta real com todos os gates com evidência PASS. |
| Gate | Gate 9 |

---

## Backlog pós-P0 (nível institucional)

Roadmap de nível máximo recebido do owner (26/08/2026) mapeado contra o P0 em `docs/ROADMAP_P1_INSTITUCIONAL.md`: dados/lineage versionados, walk-forward/Monte Carlo/leakage no Research Engine, dossiê formal de promoção SHADOW→ACTIVE, laboratório de incidentes. Não entra antes do P0 fechar.

## Ordem de execução (dependências)

1. **P0-01** Authorization → desbloqueia o desenho correto dos próximos
2. **P0-02** Suíte G0 (usa P0-01) → prova os T1–T8 da auditoria
3. **P0-03** Exit Engine formal → alimenta o G0/T3 e o track record
4. **P0-06** Reconciliação contínua + **P0-11** drill de restart → juntos no Gateway 2
5. **P0-07** Observabilidade + **P0-10** auditoria rotina → visibilidade dos gates
6. **P0-12** Gerador de evidência de gates → materializa os vereditos
7. Em paralelo desde já: **P0-13** cycler (owner) e **P0-09** chaves demo OKX (owner)
8. **P0-08** PostgreSQL: decisão no momento em que houver mais de 1 worker
9. **P0-05** drill kill switch + **P0-14** vault → imediatamente antes da conta real
10. **P0-15** ativação humana — o último ato, com todos os `gate_evidence.json` = PASS

## Gates de Validação (critérios objetivos por gate)

Cada gate só sai de PENDING com o veredito calculado pelo gerador de
evidência (`P0-12`, `scripts/gate_evidence.py`). Marcado à mão não vale.

| Gate | Validação executada pelo gerador | Evidência | PASS exige |
|---|---|---|---|
| G1 Track record | Lê EventStore: dias contínuos desde primeiro fill, Sharpe, Sortino, drawdown, win rate, integridade da cadeia, round-trips com exit_reason | `g1_track_record.json` | ≥90 dias SEM gap >1h de ciclo, Sharpe ≥1,5, Sortino ≥2,0, DD <10%, `chain_ok=true` |
| G2 Conector + reconciliação | Executa ordem demo OKX mínima, reconcilia status, força mismatch em sandbox e verifica halt | `g2_connector.json` | Ordem demo executada + reconciliada; mismatch → halt automático comprovado |
| G3 Isolamento de execução | Tenta caminhos proibidos (API, frontend, sinal direto) e exige token válido em todos; nenhuma rota de ordem fora do gateway | `g3_isolation.json` | 100% `EXECUTION_AUTH_REQUIRED`/`DIRECT_EXECUTION_FORBIDDEN`; token exige decision_hash válido |
| G4 Idempotência + kill switch | Replay N× do mesmo correlation_id; drill de kill switch engajado com ordens abertas | `g4_idempotency.json` | Replay → exatamente 1 ordem; drill → 0 ordens pós-halt, cancelamento <1s |
| G5 Segredos | Scan do repo: nenhuma chave em arquivo versionado; conectores leem só env | `g5_secrets.json` | Scan limpo + chaves só de vault/env |
| G6 Fronteira BRL | Sem cotação → veto; cotação velha → veto; cotação fresca → limite aplicado em R$ | `g6_brl.json` | `BRL_FX_QUOTE_REQUIRED`/`STALE` comprovados nos dois sentidos |
| G7 Auditoria | Verifica cadeia hash inteira + evento de cada ordem com correlation_id completo Alpha→Signal→Order | `g7_audit.json` | Cadeia íntegra; falha injetada detectada |
| G8 Recuperação | Drill de restart: mata o processo no meio do ciclo, reinicia, reconstrói estado | `g8_recovery.json` | Estado reconstruído, zero duplicação/órfã |
| G9 Ativação humana | Confere triplo: env + arquivo assinado + chaves; tenta ativar faltando cada peça | `g9_activation.json` | Falta qualquer peça = inativo (3 testes) |
| G10 Operação | Snapshot `/v1/ops` completo (modo, health, kill, exposição, alertas) durante ciclo real | `g10_ops.json` | Nenhum alerta silencioso; todos os campos presentes |

O veredito final (`gate_evidence.py --all`) só emite PASS quando a
evidência foi CALCULADA na execução — nunca lida de comentário, README
ou declaração humana. Contrato completo do artefato (schema JSON,
regras de regeneração e procedimento por gate): `docs/gates/README.md`.

## Critério de saída do P0

> Todos os `docs/gates/evidence/*.json` = PASS, suíte G0 verde em um único run,
> 90 dias de track record aprovados, drill de kill switch e de restart documentados,
> chaves de demo validadas no OKX. Aí, e só aí, o `activate_live.py` é assinado.
