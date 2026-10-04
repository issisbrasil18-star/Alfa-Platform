"""Conector de exchange (OKX Spot, API v5) para execução live.

Alternativa à Binance a partir do geo-bloqueio 451 no Brasil (02/10/2026):
www.okx.com responde 200 do BR e possui ambiente DEMO de negociação
(header x-simulated-trating: 1) equivalente a testnet — Gate 2b pode
ser validado com chaves de demo do owner.

Mesma interface do BinanceSpotConnector (place/get/cancel/open/account),
mesmas regras: credenciais APENAS de variáveis de ambiente, idempotência
por client order id (clOrdId), fail-closed em toda falha, DEMO é o padrão
(primeiro contato com capital real só após validação completa).
Testes nunca fazem HTTP real: o transporte é injetado.
"""
import base64
import datetime
import hashlib
import hmac
import json
import re
import urllib.parse
import urllib.request

from execution.live.connector import ConnectorError

OKX_BASE = "https://www.okx.com"


def okx_instrument(symbol: str) -> str:
    """BTCUSDT -> BTC-USDT (instId do OKX). Fail-closed se não mapeável."""
    s = str(symbol).upper()
    for base in ("BTC", "ETH", "SOL", "XRP", "DOGE"):
        if s == base + "USDT":
            return f"{base}-USDT"
    raise ConnectorError(f"símbolo não suportado no OKX: {symbol}")


def okx_cl_ord_id(client_order_id: str) -> str:
    """clOrdId do OKX: somente letras e dígitos, max 32.

    O gateway gera ids 'ALFA-<hex24>'; o traço não é aceito, então é
    normalizado SEM alterar a unicidade (prefixo + hex preservados).
    """
    normalized = re.sub(r"[^A-Za-z0-9]", "", str(client_order_id))
    if not normalized:
        raise ConnectorError("client_order_id inválido para OKX")
    return ("ALFA" + normalized)[:32] if not normalized.startswith("ALFA") \
        else normalized[:32]


class OkxSpotConnector:
    """Cliente REST assinado (HMAC-SHA256 + passphrase) do OKX v5.

    `demo=True` é o padrão: opera no ambiente de negociação simulada
    do OKX (x-simulated-trading: 1). Nunca construa com chaves em strings.
    """

    def __init__(self, api_key, api_secret, passphrase,
                 demo=True, transport=None):
        if not api_key or not api_secret or not passphrase:
            raise ConnectorError(
                "credenciais ausentes: informe via variáveis de ambiente")
        self.api_key = api_key
        self.api_secret = api_secret.encode()
        self.passphrase = passphrase
        self.demo = bool(demo)
        self.base_url = OKX_BASE
        self._transport = transport or self._default_transport

    # ------------------------------------------------------------ transporte
    @staticmethod
    def _default_transport(method, url, headers, body):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read()

    # -------------------------------------------------------------- assinatura
    def _timestamp(self):
        return datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    def _sign(self, timestamp, method, path_with_query, body):
        msg = (timestamp + method + path_with_query + (body or "")).encode()
        digest = hmac.new(self.api_secret, msg, hashlib.sha256).digest()
        return base64.b64encode(digest).decode()

    def _request(self, method, path, params=None, body_obj=None, signed=False):
        params = params or {}
        path_with_query = path
        if method == "GET" and params:
            path_with_query = path + "?" + urllib.parse.urlencode(params)
        body = json.dumps(body_obj).encode() if body_obj is not None else None
        headers = {"Content-Type": "application/json"}
        if signed:
            ts = self._timestamp()
            headers.update({
                "OK-ACCESS-KEY": self.api_key,
                "OK-ACCESS-SIGN": self._sign(
                    ts, method, path_with_query,
                    body.decode() if body else ""),
                "OK-ACCESS-TIMESTAMP": ts,
                "OK-ACCESS-PASSPHRASE": self.passphrase,
            })
        if self.demo:
            headers["x-simulated-trading"] = "1"
        status, raw = self._transport(
            method, self.base_url + path_with_query, headers, body)
        try:
            payload = json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ConnectorError(f"resposta não-JSON (status {status})") from exc
        # OKX v5: HTTP pode ser 200 com {"code": "5xxxx", ...} = erro real
        if status >= 400:
            raise ConnectorError(f"exchange retornou {status}: {payload}")
        if isinstance(payload, dict) and str(payload.get("code", "0")) != "0":
            raise ConnectorError(f"OKX rejeitou (code {payload.get('code')}): "
                                 f"{payload.get('msg', '')}")
        return payload

    # ------------------------------------------------------------ ciclo de ordem
    def ping(self):
        return self._request("GET", "/api/v5/public/time")

    def exchange_info(self, symbol):
        inst = okx_instrument(symbol)
        return self._request("GET", "/api/v5/public/instruments",
                             {"instType": "SPOT", "instId": inst})

    def place_limit_order(self, symbol, side, qty, price, client_order_id):
        """LIMIT spot. clOrdId garante idempotência (reenvio do mesmo id não
        duplica a ordem)."""
        return self._request("POST", "/api/v5/trade/order", body_obj={
            "instId": okx_instrument(symbol),
            "tdMode": "cash",
            "side": str(side).lower(),
            "ordType": "limit",
            "sz": str(float(qty)),
            "px": str(float(price)),
            "clOrdId": okx_cl_ord_id(client_order_id),
        }, signed=True)

    def place_market_order(self, symbol, side, qty, client_order_id):
        # tgtCcy=base_ccy: sz em moeda base (mesma semântica da Binance)
        return self._request("POST", "/api/v5/trade/order", body_obj={
            "instId": okx_instrument(symbol),
            "tdMode": "cash",
            "side": str(side).lower(),
            "ordType": "market",
            "sz": str(float(qty)),
            "tgtCcy": "base_ccy",
            "clOrdId": okx_cl_ord_id(client_order_id),
        }, signed=True)

    def get_order(self, symbol, client_order_id):
        return self._request("GET", "/api/v5/trade/order", {
            "instId": okx_instrument(symbol),
            "clOrdId": okx_cl_ord_id(client_order_id)}, signed=True)

    def cancel_order(self, symbol, client_order_id):
        return self._request("POST", "/api/v5/trade/cancel-order", body_obj={
            "instId": okx_instrument(symbol),
            "clOrdId": okx_cl_ord_id(client_order_id),
        }, signed=True)

    def open_orders(self, symbol=None):
        params = {}
        if symbol:
            params["instId"] = okx_instrument(symbol)
        return self._request("GET", "/api/v5/trade/orders-pending",
                             params, signed=True)

    def account_info(self):
        return self._request("GET", "/api/v5/account/balance", signed=True)
