#!/usr/bin/env python3
"""Gate 4 — CLI do kill switch live.

Uso (a partir da raiz do repo, com PYTHONPATH do core):
  PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py status
  PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py engage "motivo"
  PYTHONPATH=modules/qsx-aos python3 scripts/kill_switch.py release
"""
import argparse
import sys

sys.path.insert(0, "modules/qsx-aos")

from core.event_store.event_store import EventStore  # noqa: E402
from execution.live.kill_switch import RELEASE_CONFIRM, KillSwitch  # noqa: E402

STATE_DIR = "live_state"


def main():
    parser = argparse.ArgumentParser(description="Kill switch de execução live")
    parser.add_argument("action", choices=["status", "engage", "release"])
    parser.add_argument("reason", nargs="?", default="engajamento manual")
    parser.add_argument("--store", default="alfa_events.db")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args()

    ks = KillSwitch(STATE_DIR)
    store = EventStore(args.store)

    if args.action == "status":
        if ks.engaged():
            print(f"HALTED — {ks.reason()}")
            return 2
        print("CLEAR — execução live não está interrompida pelo kill switch")
        return 0
    if args.action == "engage":
        ks.engage(args.reason, store=store)
        print(f"HALTED — {args.reason}")
        return 0
    if not args.yes:
        print(f"release exige --yes e digitar exatamente: {RELEASE_CONFIRM}")
        return 1
    confirm = input(f"Digite {RELEASE_CONFIRM}: ")
    ks.release(confirm, store=store)
    print("CLEAR")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
