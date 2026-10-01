#!/usr/bin/env python3
"""Gate 9 — ativação EXPLÍCITA e humana do modo live.

Este script existe para tornar a ativação um ato deliberado e auditável.
Ele NÃO ativa sozinho: escreve o rascunho de live_activation.json e o
evento LIVE_ACTIVATION_PENDING no EventStore. A ativação só vale quando:
  1. você revisa o arquivo,
  2. define ALFA_LIVE_ENABLED=1 no ambiente da máquina que executa,
  3. as chaves vêm de vault/variáveis de ambiente (nunca de arquivo),
  4. primeiro no TESTNET (binance_spot_testnet).

Uso:
  PYTHONPATH=modules/qsx-aos python3 scripts/activate_live.py --by "Ronal" \\
      --exchange binance_spot_testnet --max-order-notional 100 \\
      --max-global-notional 500
"""
import argparse
import json
import os
import sys

sys.path.insert(0, "modules/qsx-aos")

from core.event_store.event_store import EventStore  # noqa: E402
from execution.live.gateway import ACTIVATION_CONFIRM  # noqa: E402

STATE_DIR = "live_state"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--by", required=True, help="nome de quem ativa")
    parser.add_argument("--exchange", default="binance_spot_testnet",
                        choices=["binance_spot_testnet", "binance_spot"])
    parser.add_argument("--max-order-notional", type=float, default=100.0)
    parser.add_argument("--max-global-notional", type=float, default=500.0)
    parser.add_argument("--store", default="alfa_events.db")
    args = parser.parse_args()

    os.makedirs(STATE_DIR, exist_ok=True)
    activation = {
        "activated_by": args.by,
        "activated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "exchange": args.exchange,
        "confirm": ACTIVATION_CONFIRM,
        "max_order_notional": args.max_order_notional,
        "max_global_notional": args.max_global_notional,
    }
    path = os.path.join(STATE_DIR, "live_activation.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(activation, fh, indent=2)
    EventStore(args.store).append(
        "LIVE_ACTIVATION_PENDING", activation,
        correlation_id="activation")
    print(f"rascunho de ativação escrito: {path}")
    print("PRÓXIMOS PASSOS OBRIGATÓRIOS:")
    print(" 1. revise o arquivo acima (é um documento de risco)")
    print(" 2. exporte ALFA_LIVE_ENABLED=1 na máquina que executa")
    print(" 3. forneça ALFA_LIVE_API_KEY/ALFA_LIVE_API_SECRET via vault")
    print(" 4. comece SEMPRE pelo testnet (binance_spot_testnet)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
