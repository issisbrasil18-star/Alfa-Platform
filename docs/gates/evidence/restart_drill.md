# Restart Drill — evidência (P0-11)

Gerado em 2026-10-06T20:21:04.598577+00:00 por `scripts/restart_drill.py` (SIGKILL real, não simulação).

Procedimento: worker anexa fills no EventStore em loop; processo morto com SIGKILL no meio; store reaberto (WAL); cadeia verificada; State Engine reconstrói; replay do último evento; resubmit da mesma ordem; reconcile_all pós-restart.

| Check | Resultado | Detalhe |
|---|---|---|
| sigkill_mid_cycle | ✅ PASS | worker morto com SIGKILL |
| chain_integrity_after_kill | ✅ PASS | events=23 broken=None |
| state_reconstructed | ✅ PASS | positions={"BTCUSDT": 23.0} |
| replay_no_duplication | ✅ PASS | events=23 (antes=23) |
| resubmit_already_placed | ✅ PASS | r1=placed r2=already_placed |
| reconcile_after_restart_clean | ✅ PASS | checked=1 |

**Veredito: PASS**
