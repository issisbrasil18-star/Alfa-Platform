"""Conector de exchange (Binance Spot) para execução live.

Gate 2 (LIVE_READINESS): conector autenticado com ciclo de vida de ordem,
idempotência por client_order_id e suporte a testnet. As credenciais vêm
APENAS de variáveis de ambiente (vault em produção) — nunca de código,
commit ou arquivo versionado.

Sem ativação (Gate 9) nenhum gateway usa este conector. Testes nunca
fazem HTTP real: o transporte é injetado.
"""
import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request

TESTNET_BASE = "https://testnet.binance.vision/api"
PROD_BASE = "https://api.binance.com/api"


class ConnectorError(Exception):
    """Falha de comunicação ou resposta inválida da exchange. Fail-closed."""


class BinanceSpotConnector:
    """Cliente REST assinado (HMAC-SHA256) da Binance Spot.

    `testnet=True` é o padrão: primeiro contato com capital real só após
    validação completa em testnet. Nunca construa com chaves em strings.
    """

    def __init__(self, api_key, api_secret, testnet=True, transport=None):
        if not api_key or not api_secret:
            raise ConnectorError("credenciais ausentes: informe via variáveis de ambiente")
        self.api_key = api_key
        self.api_secret = api_secret.encode()
        self.base_url = TESTNET_BASE if testnet else PROD_BASE
        self.testnet = testnet
        # transport: função(method, url, headers, body_bytes) -> (status, body_bytes)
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
    def _sign(self, params: dict):
        params = dict(params)
        params["timestamp"] = int(time.time() * 1000)
        params["recvWindow"] = 5000
        query = urllib.parse.urlencode(params)
        signature = hmac.new(self.api_secret, query.encode(), hashlib.sha256).hexdigest()
        return query + "&signature=" + signature

    def _request(self, method, path, params=None, signed=False):
        params = params or {}
        url = self.base_url + path
        headers = {"X-MBX-APIKEY": self.api_key}
        body = None
        if signed:
            query = self._sign(params)
            if method == "GET":
                url += "?" + query
            else:
                body = query.encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif method == "GET" and params:
            url += "?" + urllib.parse.urlencode(params)
        status, raw = self._transport(method, url, headers, body)
        try:
            payload = json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ConnectorError(f"resposta não-JSON (status {status})") from exc
        if status >= 400:
            raise ConnectorError(f"exchange retornou {status}: {payload}")
        return payload

    # ------------------------------------------------------------ ciclo de ordem
    def ping(self):
        return self._request("GET", "/api/v3/ping")

    def exchange_info(self, symbol):
        return self._request("GET", "/api/v3/exchangeInfo", {"symbol": symbol})

    def place_limit_order(self, symbol, side, qty, price, client_order_id):
        """LIMIT order. `client_order_id` garante idempotência: reenvio do
        mesmo id não cria ordem duplicada na exchange."""
        return self._request("POST", "/api/v3/order", {
            "symbol": symbol, "side": side, "type": "LIMIT",
            "timeInForce": "GTC", "quantity": qty, "price": price,
            "newClientOrderId": client_order_id}, signed=True)

    def place_market_order(self, symbol, side, qty, client_order_id):
        return self._request("POST", "/api/v3/order", {
            "symbol": symbol, "side": side, "type": "MARKET",
            "quantity": qty, "newClientOrderId": client_order_id}, signed=True)

    def get_order(self, symbol, client_order_id):
        return self._request("GET", "/api/v3/order", {
            "symbol": symbol, "origClientOrderId": client_order_id}, signed=True)

    def cancel_order(self, symbol, client_order_id):
        return self._request("DELETE", "/api/v3/order", {
            "symbol": symbol, "origClientOrderId": client_order_id}, signed=True)

    def open_orders(self, symbol=None):
        params = {"symbol": symbol} if symbol else {}
        return self._request("GET", "/api/v3/openOrders", params, signed=True)

    def account_info(self):
        return self._request("GET", "/api/v3/account", signed=True)
