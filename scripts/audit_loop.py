#!/usr/bin/env python3
"""P0-10 — auditoria como ROTINA (loop contínuo).

Roda AuditCheck a cada intervalo; todo FAIL emite AUDIT_ALERT no
EventStore (que aparece como ALERTA no /v1/ops) e sai com código 2.
Cadeia adulterada: o EventStore se recusa a carregar (fail-closed) —
o erro aqui é a detecção; o loop não opera sobre store corrompido.

Uso:
  python3 scripts/audit_loop.py --store alfa_events.db \
      --interval 300 --out audit.jsonl
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "modules", "qsx-aos"))

from core.event_store.event_store import EventStore, EventStoreError  # noqa: E402
from observability.audit_check import AuditCheck, AuditCheckError   # noqa: E402


def emit(out_path, report):
    line = json.dumps({"ts": datetime.now(timezone.utc).isoformat(),
                       **report}, ensure_ascii=False, default=str)
    print(line, flush=True)
    if out_path:
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", default=os.environ.get(
        "ALFA_EVENT_STORE_PATH", "alfa_events.db"))
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--out", default="audit.jsonl")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    print(f"audit loop: store={args.store} intervalo={args.interval}s",
          flush=True)
    while True:
        try:
            # reabre a cada ciclo: store adulterado no disco = detectado
            # na carga, < 1 ciclo depois da adulteração
            store = EventStore(args.store)
            report = AuditCheck(store).run()
            emit(args.out, report)
            if report["verdict"] != "PASS":
                raise SystemExit(2)
        except EventStoreError as exc:
            emit(args.out, {"verdict": "FAIL", "chain_ok": False,
                            "error": str(exc), "findings": [
                                {"code": "EVENT_CHAIN_BROKEN",
                                 "detail": str(exc)}]})
            raise SystemExit(2)
        except AuditCheckError as exc:
            emit(args.out, {"verdict": "FAIL", "error": str(exc)})
            raise SystemExit(2)
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
