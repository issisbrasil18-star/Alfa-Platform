#!/usr/bin/env python3
"""Gate 2 — verificação de conectividade com a Binance Spot Testnet.

Sem chaves: valida ping e sincronia de relógio (públicos).
Com ALFA_LIVE_API_KEY/SECRET no ambiente: valida assinatura via /account.

Uso:
  python3 scripts/testnet_check.py
  ALFA_LIVE_API_KEY=... ALFA_LIVE_API_SECRET=... python3 scripts/testnet_check.py --account
"""
import argparse
import json
import sys
import time
import urllib.request

BASE = "https://testnet.binance.vision/api"
MAX_DRIFT_MS = 1000


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 451:
            raise SystemExit(
                "BLOQUEIO 451: a testnet da Binance se recusa a atender "
                "neste país/rede. Rode na máquina que vai operar ou escolha "
                "outra corretora acessível.")
        raise SystemExit(f"HTTP {exc.code} ao acessar a testnet")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--account", action="store_true",
                        help="valida assinatura (requer chaves no ambiente)")
    args = parser.parse_args()

    print(f"[1/3] ping {BASE}/v3/ping ...")
    ping = get("/v3/ping")
    print("      OK:", ping)

    print("[2/3] sincronia de relógio ...")
    t0 = time.time() * 1000
    server = get("/v3/time")["serverTime"]
    local = time.time() * 1000
    drift = int(server - (t0 + local) / 2)
    status = "OK" if abs(drift) <= MAX_DRIFT_MS else "DRIFT ALTO"
    print(f"      {status}: drift local≈{drift} ms (teto {MAX_DRIFT_MS} ms)")
    if abs(drift) > MAX_DRIFT_MS:
        return 2

    if not args.account:
        print("[3/3] conta: pulada (use --account com chaves de TESTNET)")
        print("\nTESTNET ACESSÍVEL — próximo passo: chaves de testnet + --account")
        return 0

    print("[3/3] conta assinada ...")
    sys.path.insert(0, "modules/qsx-aos")
    import os
    from execution.live.connector import BinanceSpotConnector, ConnectorError
    key = os.environ.get("ALFA_LIVE_API_KEY")
    secret = os.environ.get("ALFA_LIVE_API_SECRET")
    if not key or not secret:
        print("      chaves ausentes no ambiente")
        return 1
    connector = BinanceSpotConnector(key, secret, testnet=True)
    try:
        acct = connector.account_info()
        balances = [b for b in acct.get("balances", [])
                    if float(b["free"]) + float(b["locked"]) > 0]
        print(f"      OK: {len(balances)} saldos virtuais não zerados")
        for b in balances[:5]:
            print(f"        {b['asset']}: {b['free']} free")
        return 0
    except ConnectorError as exc:
        print(f"      FALHA: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
