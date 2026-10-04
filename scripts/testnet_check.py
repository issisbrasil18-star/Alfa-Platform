#!/usr/bin/env python3
"""Gate 2/2b — verificação de conectividade com a testnet/demo da corretora.

Padrão Binance (LEGADO no BR — api/testnet respondem 451): --exchange binance
Padrão recomendado no Brasil: --exchange okx (demo, www.okx.com acessível)

Sem chaves: valida ping e sincronia de relógio (endpoints públicos).
Com chaves no ambiente: valida assinatura e saldo.

Uso:
  python3 scripts/testnet_check.py                       # OKX demo (padrão novo)
  python3 scripts/testnet_check.py --exchange okx --account
  python3 scripts/testnet_check.py --exchange binance    # se rodar fora do BR
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASES = {
    "binance": "https://testnet.binance.vision/api",
    "okx": "https://www.okx.com",
}
MAX_DRIFT_MS = 1000


def http_get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "AlfaPlatform/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, None


def check_okx(args):
    base = BASES["okx"]
    print(f"[1/3] ping {base}/api/v5/public/time ...")
    status, data = http_get(base + "/api/v5/public/time")
    if status != 200:
        raise SystemExit(f"FALHA: HTTP {status} no OKX")
    print("      OK: API pública acessível")

    print("[2/3] sincronia de relógio ...")
    t0 = time.time() * 1000
    server_ts = int(data["data"][0]["ts"])
    drift = int(server_ts - (t0 + time.time() * 1000) / 2)
    status_drift = "OK" if abs(drift) <= MAX_DRIFT_MS else "DRIFT ALTO"
    print(f"      {status_drift}: drift local≈{drift} ms (teto {MAX_DRIFT_MS} ms)")
    if abs(drift) > MAX_DRIFT_MS:
        return 2

    if not args.account:
        print("[3/3] conta demo: pulada (crie chaves de DEMO no OKX e use --account)")
        print("\nOKX ACESSÍVEL — próximo passo: chaves de conta DEMO + --account")
        print("O conector OKX usa x-simulated-trading: 1 (demo) por padrão.")
        return 0

    print("[3/3] conta demo assinada ...")
    sys.path.insert(0, "modules/qsx-aos")
    from execution.live.okx import OkxSpotConnector, ConnectorError
    key = os.environ.get("ALFA_LIVE_API_KEY")
    secret = os.environ.get("ALFA_LIVE_API_SECRET")
    passphrase = os.environ.get("ALFA_OKX_PASSPHRASE")
    if not key or not secret or not passphrase:
        print("      chaves ausentes: ALFA_LIVE_API_KEY, ALFA_LIVE_API_SECRET, ALFA_OKX_PASSPHRASE")
        return 1
    connector = OkxSpotConnector(key, secret, passphrase, demo=True)
    try:
        acct = connector.account_info()
        details = acct.get("data", [{}])[0].get("details", [])
        shown = 0
        for d in details:
            total = float(d.get("eq") or 0)
            if total > 0 and shown < 5:
                print(f"        {d['ccy']}: eq {d.get('eq')} (demo)")
                shown += 1
        print(f"      OK: assinatura validada, {len(details)} moedas no saldo demo")
        return 0
    except ConnectorError as exc:
        print(f"      FALHA: {exc}")
        return 1


def check_binance(args):
    base = BASES["binance"]
    print(f"[1/3] ping {base}/v3/ping ...")
    status, _ = http_get(base + "/v3/ping")
    if status == 451:
        raise SystemExit(
            "BLOQUEIO 451: a testnet da Binance se recusa a atender "
            "neste país/rede (BR desde 02/10/2026). Use --exchange okx.")
    if status != 200:
        raise SystemExit(f"HTTP {status} ao acessar a testnet")
    print("      OK")

    print("[2/3] sincronia de relógio ...")
    _, tdata = http_get(base + "/v3/time")
    t0 = time.time() * 1000
    drift = int(tdata["serverTime"] - (t0 + time.time() * 1000) / 2)
    print(f"      drift local≈{drift} ms (teto {MAX_DRIFT_MS} ms)")
    if abs(drift) > MAX_DRIFT_MS:
        return 2

    if not args.account:
        print("[3/3] conta: pulada (use --account com chaves de TESTNET)")
        print("\nTESTNET ACESSÍVEL — próximo passo: chaves de testnet + --account")
        return 0

    print("[3/3] conta assinada ...")
    sys.path.insert(0, "modules/qsx-aos")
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
        return 0
    except ConnectorError as exc:
        print(f"      FALHA: {exc}")
        return 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exchange", choices=["okx", "binance"], default="okx",
                        help="okx (padrão, acessível no BR) ou binance")
    parser.add_argument("--account", action="store_true",
                        help="valida assinatura (requer chaves de demo/testnet)")
    args = parser.parse_args()
    if args.exchange == "okx":
        return check_okx(args)
    return check_binance(args)


if __name__ == "__main__":
    raise SystemExit(main())
