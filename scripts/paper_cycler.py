#!/usr/bin/env python3
"""Gate 1 — constrói o track record paper automaticamente.

Roda ciclos paper contra a API local em intervalo fixo e registra cada
resultado em JSONL com timestamp. Deixe rodando na máquina que hospeda
a API (systemd/tmux). O track record de 90 dias começa AQUI.

Uso:
  python3 scripts/paper_cycler.py --interval 300 --api http://127.0.0.1:8000
  python3 scripts/paper_cycler.py --once        # um ciclo e sai
"""
import argparse
import json
import time
import urllib.request
from datetime import datetime, timezone


def run_cycle(api, symbol, equity):
    body = json.dumps({"symbol": symbol, "equity": equity}).encode()
    req = urllib.request.Request(f"{api}/v1/paper/run", data=body,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--symbol", default="BTCUSDT")
    parser.add_argument("--equity", type=float, default=10000.0)
    parser.add_argument("--interval", type=int, default=300)
    parser.add_argument("--out", default="track_record.jsonl")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    while True:
        ts = datetime.now(timezone.utc).isoformat()
        try:
            result = run_cycle(args.api, args.symbol, args.equity)
            line = {"ts": ts, "symbol": args.symbol,
                    "outcome": result.get("outcome"),
                    "correlation_id": result.get("correlation_id"),
                    "reason": result.get("reason")}
        except Exception as exc:  # falha do ciclo não pode parar o cycler
            line = {"ts": ts, "error": str(exc)}
        with open(args.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
        print(json.dumps(line), flush=True)
        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
