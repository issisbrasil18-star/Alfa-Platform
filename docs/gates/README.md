# Gates de Validação — Contrato de Evidência

Como cada gate dos 10 de `docs/LIVE_READINESS.md` sai de PENDING.
Regra única: **PASS é calculado, nunca declarado**. O gerador
`scripts/gate_evidence.py` (P0-12) inspeciona o sistema, executa as
validações e emite o artefato; um gate sem artefato vigente = PENDING.

## Formato do artefato — `docs/gates/evidence/<gate>.json`

```json
{
  "gate": "G1",
  "name": "Track record",
  "generated_at": "2026-10-06T15:42:00Z",
  "generator": "scripts/gate_evidence.py @ <commit>",
  "verdict": "PASS | FAIL",
  "inputs": { "store_path": "...", "window_days": 90 },
  "checks": [
    { "name": "sharpe_min", "expected": ">= 1.5", "actual": 1.72,
      "pass": true },
    { "name": "chain_ok", "expected": true, "actual": true, "pass": true }
  ],
  "notes": "campo livre para contexto; JAMAIS muda o veredito"
}
```

Regras do contrato:

- `verdict` = PASS **somente** se todos os `checks[].pass` são true,
  calculados na execução. Notas, README ou afirmação humana não alteram.
- Artefato é regenerado a cada run; não existe "PASS histórico".
- Um FAIL em qualquer check halt tudo: nenhum gate posterior é ativado
  com um anterior vermelho.
- Evidências com mais de 24h não valem para ativação de conta real —
  regenerar no dia.

## Procedimento por gate

### G1 · Track record (`g1_track_record.json`)
O gerador lê o EventStore do cycler (JSONL + SQLite), computa dias
contínuos desde o primeiro PAPER_FILL, Sharpe, Sortino, drawdown, win
rate e integridade da cadeia. **PASS exige:** ≥ 90 dias sem gap de ciclo
> 1h, Sharpe ≥ 1,5, Sortino ≥ 2,0, DD < 10%, `chain_ok` verdadeiro,
todo round-trip com `exit_reason`.

### G2 · Conector + reconciliação (`g2_connector.json`)
Executa ordem demo mínima no OKX (chaves DEMO do owner no vault),
reconcilia o status remoto e força um mismatch em sandbox para provar
o halt automático. **PASS exige:** ordem demo executada e reconciliada,
mismatch → `KILL_SWITCH_ENGAGED` comprovado, drift de relógio < 1s.

### G3 · Isolamento de execução (`g3_isolation.json`)
Varre as rotas da API (nenhuma rota de ordem), tenta invocar o gateway
sem token e com token adulterado, confere que toda ordem exige
`ExecutionAuthorization` com `decision_hash` válido (P0-01).
**PASS exige:** 100% das tentativas de bypass resultam em
`EXECUTION_AUTH_REQUIRED` / `DIRECT_EXECUTION_FORBIDDEN`.

### G4 · Idempotência + kill switch (`g4_idempotency.json`)
Replay N× do mesmo `correlation_id` (suíte G0/T4) e drill de kill switch
com ordem pendente. **PASS exige:** replay → exatamente 1 ordem,
1 posição; drill → 0 ordens pós-halt, cancelamento < 1s.

### G5 · Segredos (`g5_secrets.json`)
Scan do repositório (nomes e conteúdo) por chaves API, secret, senha,
passphrase; confere que conectores leem só de env/vault.
**PASS exige:** zero chaves em arquivo versionado, `.env` fora do git.

### G6 · Fronteira BRL (`g6_brl.json`)
Exercita `LiveRiskLimits` nos quatro cenários: sem cotação → veto
(`BRL_FX_QUOTE_REQUIRED`), cotação vencida → veto (`BRL_FX_QUOTE_STALE`),
cotação fresca → limite aplicado em R$, ordem acima de R$ 250 / global
acima de R$ 1.000 → veto. **PASS exige:** os quatro comportamentos
confirmados na execução (suíte G0/T5-T6).

### G7 · Auditoria (`g7_audit.json`)
Verifica a cadeia hash inteira do EventStore, confere que cada ordem
tem lineage Alpha→Signal→Order com `correlation_id` ponta a ponta, e
injeta uma alteração para provar detecção. **PASS exige:** cadeia
íntegra + falha injetada detectada.

### G8 · Recuperação (`g8_recovery.json`)
Drill de restart: interrompe o processo no meio de um ciclo com ordem
pendente, reinicia, reconstrói estado via State Engine.
**PASS exige:** estado reconstruído, zero duplicação, zero órfã.

### G9 · Ativação humana (`g9_activation.json`)
Confere o triplo (flag env + `live_activation.json` assinado + chaves
vault) e tenta ativar faltando cada peça individualmente.
**PASS exige:** falta qualquer peça = gateway inativo (3 contra-provas).

### G10 · Operação (`g10_ops.json`)
Snapshot de `/v1/ops` (P0-07) durante um ciclo real do cycler: modo,
health, uptime, kill switch, status de gates, mercado (fonte/latência/
frescura), exposição por ordem e global, ordens submetidas/preenchidas/
rejeitadas, posições, reconciliação, alertas. **PASS exige:** todos os
campos presentes, nenhum alerta silencioso.

## Suíte G0 (P0-02) — a espinha dorsal da evidência

`modules/qsx-aos/tests/g0/` roda os T1–T8 num único run determinístico
(sem chaves de exchange). Os checks acima referenciam esses testes:
um gate que depende de um T não passa se o T não passa.

| T | Prova | Barreira acionada |
|---|---|---|
| T1 | nenhuma rota/invocação direta executa | `EXECUTION_AUTH_REQUIRED`, `DIRECT_EXECUTION_FORBIDDEN` |
| T2 | candle em formação nunca entra | descarte na fonte Coinbase |
| T3 | entrada sem plano de saída proibida | `EXIT_PLAN_REQUIRED` |
| T4 | mesmo correlation_id = 1 ordem, 1 posição | idempotência + replay |
| T5 | R$ 250/ordem e R$ 1.000 global | veto por ordem e global |
| T6 | cotação BRL obrigatória e fresca | `BRL_FX_QUOTE_REQUIRED` / `STALE` |
| T7 | kill switch engajado para tudo | `KILL_SWITCH_ACTIVE` |
| T8 | exchange fora trava o sistema | fail-closed + halt automático |
