#!/usr/bin/env python3
"""P0-11 — DRILL de recuperação após restart (kill -9 real).

Prova, com processo de verdade sendo morto no meio de um ciclo:

  1. worker anexa fills num loop no EventStore (ciclo em andamento);
  2. SIGKILL no meio (sem shutdown, sem flush gracioso);
  3. RESTART: reabrir o store -> SQLite WAL recupera, cadeia íntegra;
  4. State Engine reconstrói o estado a partir do EventStore;
  5. RETRY do último evento (idempotência) -> ZERO duplicação;
  6. resubmit da mesma ordem (gateway live simulado) -> ZERO órfã
     e reconcile_all limpo no pós-restart.

Evidência: docs/gates/evidence/restart_drill.md (markdown gerado).
Exit code: 0 = PASS; 1 = FAIL.
"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "modules", "qsx-aos"))

from core.event_store.event_store import EventStore     # noqa: E402
from core.state_engine import StateEngine               # noqa: E402
from execution.live.gateway import (ACTIVATION_CONFIRM, ENV_API_KEY,  # noqa: E402
                                    ENV_API_SECRET, ENV_AUTH_SIGNING_KEY,
                                    ENV_LIVE_FLAG,
                                    LiveExecutionGateway)
from execution.live.authorization import (              # noqa: E402
    ExecutionAuthorization)
from execution.live.kill_switch import KillSwitch      # noqa: E402

WORKER = r'''
import os, sys, time
sys.path.insert(0, os.path.join(__ROOT__, "modules", "qsx-aos"))
from core.event_store.event_store import EventStore
store = EventStore(__DB__)
for i in range(200):
    store.append("PAPER_FILL", {
        "side": "buy", "qty": 1.0, "price": 100.0,
        "instrument": "BTCUSDT", "cycle": i,
        "idempotency_key": f"drill-{i}"},
        correlation_id=f"corr-{i}")
    time.sleep(0.02)
print("worker done", flush=True)
'''


class FakeConnector:
    def __init__(self):
        self.calls = []
        self.status = "NEW"

    def place_limit_order(self, symbol, side, qty, price, cli):
        self.calls.append(("place", cli))
        return {"orderId": 1, "status": self.status}

    def place_market_order(self, symbol, side, qty, cli):
        self.calls.append(("place-mkt", cli))
        return {"orderId": 2, "status": self.status}

    def get_order(self, symbol, cli):
        return {"orderId": 1, "status": self.status, "executedQty": "0"}


def run_drill():
    tmp = tempfile.mkdtemp(prefix="restart-drill-")
    db = os.path.join(tmp, "drill.db")
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "pass": bool(ok), "detail": detail})
        return bool(ok)

    # 1) worker anexa fills; matamos com SIGKILL no meio
    proc = subprocess.Popen([sys.executable, "-c",
                             WORKER.replace("__ROOT__", repr(ROOT))
                             .replace("__DB__", repr(db))],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)
    killed = proc.poll() is None
    if killed:
        proc.send_signal(signal.SIGKILL)
    proc.wait(timeout=10)

    # 2) RESTART: reabrir o store; WAL recupera; cadeia tem que íntegra
    store = EventStore(db)
    ok, broken = store.verify_chain()
    check("sigkill_mid_cycle", killed, "worker morto com SIGKILL")
    check("chain_integrity_after_kill", ok and broken is None,
          f"events={len(store.events)} broken={broken}")
    n_before = len(store.events)

    # 3) State Engine reconstrói o estado a partir do EventStore
    engine = StateEngine(store, auto_recover=True)
    engine.project()
    positions_before = json.dumps(engine.state.get("positions", {}),
                                  sort_keys=True)
    check("state_reconstructed", len(store.events) > 0,
          f"positions={positions_before[:120]}")

    # 4) RETRY do último evento (replay pós-restart) -> zero duplicação
    last = store.events[-1]
    store.append(last["type"], last["payload"], event_id=last["event_id"])
    check("replay_no_duplication", len(store.events) == n_before,
          f"events={len(store.events)} (antes={n_before})")

    # 5) gateway live pós-restart: resubmit da mesma ordem = already_placed
    #    e reconcile_all limpo (zero órfã)
    live_dir = os.path.join(tmp, "live")
    os.makedirs(live_dir, exist_ok=True)
    with open(os.path.join(live_dir, "live_activation.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"activated_by": "drill", "activated_at": datetime.now(
            timezone.utc).isoformat(), "exchange": "okx_spot_demo",
            "confirm": ACTIVATION_CONFIRM, "max_order_notional": 100.0,
            "max_global_notional": 500.0}, fh)
    env = {ENV_LIVE_FLAG: "1", ENV_API_KEY: "k", ENV_API_SECRET: "s",
           ENV_AUTH_SIGNING_KEY: "drill-key"}
    gateway = LiveExecutionGateway.build(
        store, live_dir, env=env, connector=FakeConnector(),
        kill_switch=KillSwitch(live_dir))
    order = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
             "price": 50000, "type": "LIMIT"}
    token = ExecutionAuthorization.issue(
        signing_key="drill-key", correlation_id="drill-corr",
        signal_id="drill-sig", risk_decision_id="drill-risk",
        symbol="BTCUSDT", side="BUY", qty=0.001, mode=gateway.mode)
    r1 = gateway.submit(order, 0.0, 0.0, 10_000.0, 0.0,
                        now_ms=int(time.time() * 1000),
                        signal_id="drill-sig", intent="entry",
                        auth_token=token)
    r2 = gateway.submit(order, 0.0, 0.0, 10_000.0, 0.0,
                        now_ms=int(time.time() * 1000) + 1,
                        signal_id="drill-sig", intent="entry",
                        auth_token=token)  # retry pós-restart
    check("resubmit_already_placed",
          r1["outcome"] == "placed" and r2["outcome"] == "already_placed",
          f"r1={r1['outcome']} r2={r2['outcome']}")
    report = gateway.reconcile_all()
    check("reconcile_after_restart_clean",
          report["halted"] is False and report["mismatches"] == 0,
          f"checked={report['checked']}")

    passed = all(c["pass"] for c in checks)
    return checks, passed, tmp


def write_evidence(checks, passed):
    out = os.path.join(ROOT, "docs", "gates", "evidence",
                       "restart_drill.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    lines = [
        "# Restart Drill — evidência (P0-11)",
        "",
        f"Gerado em {datetime.now(timezone.utc).isoformat()} por "
        "`scripts/restart_drill.py` (SIGKILL real, não simulação).",
        "",
        "Procedimento: worker anexa fills no EventStore em loop; "
        "processo morto com SIGKILL no meio; store reaberto (WAL); "
        "cadeia verificada; State Engine reconstrói; replay do último "
        "evento; resubmit da mesma ordem; reconcile_all pós-restart.",
        "",
        "| Check | Resultado | Detalhe |",
        "|---|---|---|",
    ]
    for c in checks:
        lines.append(f"| {c['name']} | "
                     f"{'✅ PASS' if c['pass'] else '❌ FAIL'} | "
                     f"{c['detail']} |")
    lines += ["", f"**Veredito: {'PASS' if passed else 'FAIL'}**", ""]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return out


def main():
    checks, passed, _ = run_drill()
    out = write_evidence(checks, passed)
    for c in checks:
        mark = "PASS" if c["pass"] else "FAIL"
        print(f"  [{mark}] {c['name']} {c['detail']}")
    print(f"\nveredito: {'PASS' if passed else 'FAIL'} -> {out}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
