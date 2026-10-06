#!/usr/bin/env python3
"""P0-06 — reconciliação contínua entre estado local e exchange.

Roda no startup (reconcile_all) e depois em loop fixo. Qualquer
divergência ou ordem órfã engaja o kill switch: ZERO novas ordens
até intervenção humana, alerta auditado no EventStore, relatório
determinístico no stdout/JSONL.

Fail-closed por construção:
- gateway não ativado        -> sai com erro (nada a reconciliar em paper);
- kill switch engajado       -> sai código 2 (halt registrado no store);
- divergência/órfã           -> halt e sai código 2.

Uso (na máquina que opera o live, junto ao cycler):
  python3 scripts/reconcile_loop.py --state-dir ./live_state \
      --interval 60 --out reconciliation.jsonl
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "modules", "qsx-aos"))

from core.event_store.event_store import EventStore          # noqa: E402
from execution.live.gateway import (LiveExecutionGateway,     # noqa: E402
                                    LiveNotActivated)


def emit(out_path, report):
    line = json.dumps({"ts": datetime.now(timezone.utc).isoformat(),
                       **report}, ensure_ascii=False)
    print(line, flush=True)
    if out_path:
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-dir", default="./live_state")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--out", default="reconciliation.jsonl")
    parser.add_argument("--once", action="store_true",
                        help="só a reconciliação de startup e sai")
    args = parser.parse_args()

    store = EventStore(os.path.join(args.state_dir, "alfa_events.db"))
    try:
        gateway = LiveExecutionGateway.build(store, args.state_dir)
    except LiveNotActivated as exc:
        raise SystemExit(
            f"gateway live não ativado — reconciliação contínua só faz "
            f"sense em operação live/demo ativada ({exc})")

    # startup: reconcilia TUDO antes de qualquer outra coisa
    report = gateway.reconcile_all()
    emit(args.out, {"phase": "startup", **report})
    if report["halted"]:
        raise SystemExit(2)

    if args.once:
        return

    print(f"reconcile loop ativo: intervalo {args.interval}s", flush=True)
    while True:
        time.sleep(args.interval)
        try:
            report = gateway.reconcile_all()
        except Exception as exc:  # rede morta, conector fora: para tudo
            emit(args.out, {"phase": "loop", "error": str(exc), "halted": True})
            raise SystemExit(2)
        emit(args.out, {"phase": "loop", **report})
        if report["halted"]:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
