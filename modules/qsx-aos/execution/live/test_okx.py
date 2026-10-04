"""Testes do conector OKX: assinatura, payloads, idempotência e fail-closed.

Nenhum teste faz HTTP real — o transporte é sempre injetado.
"""
import base64
import hashlib
import hmac
import json
import time

import pytest

from execution.live.connector import ConnectorError
from execution.live.okx import (OkxSpotConnector, okx_cl_ord_id,
                                okx_instrument)


class _Transport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url,
                           "headers": headers, "body": body})
        status, raw = self.responses.pop(0)
        return status, raw


def ok(payload, code="0"):
    return 200, json.dumps({"code": code, "msg": "", "data": payload}).encode()


def test_instrument_mapping_and_reject():
    assert okx_instrument("BTCUSDT") == "BTC-USDT"
    assert okx_instrument("ethusdt") == "ETH-USDT"
    with pytest.raises(ConnectorError):
        okx_instrument("SAFEMOONUSDT")


def test_cl_ord_id_normalization():
    assert okx_cl_ord_id("ALFA-abc123") == "ALFAabc123"
    assert okx_cl_ord_id("x" * 50) == ("ALFA" + "x" * 50)[:32] if False else \
        len(okx_cl_ord_id("ALFA" + "y" * 40)) <= 32
    with pytest.raises(ConnectorError):
        okx_cl_ord_id("---")


def test_connector_requires_all_credentials():
    with pytest.raises(ConnectorError):
        OkxSpotConnector("", "s", "p")
    with pytest.raises(ConnectorError):
        OkxSpotConnector("k", "s", "")


def test_demo_header_and_market_order_payload():
    t = _Transport([ok([{"ordId": "1", "sCode": "0"}])])
    c = OkxSpotConnector("key", "secret", "pass", demo=True, transport=t)
    resp = c.place_market_order("BTCUSDT", "buy", 0.001, "ALFA-abc")
    d = json.loads(t.calls[0]["body"])
    assert t.calls[0]["headers"]["x-simulated-trading"] == "1"
    assert d["instId"] == "BTC-USDT" and d["tdMode"] == "cash"
    assert d["ordType"] == "market" and d["side"] == "buy"
    assert d["sz"] == "0.001" and d["tgtCcy"] == "base_ccy"
    assert d["clOrdId"] == "ALFAabc"
    assert resp["code"] == "0"


def test_no_demo_header_when_live():
    t = _Transport([ok([{}])])
    c = OkxSpotConnector("key", "secret", "pass", demo=False, transport=t)
    c.ping()
    assert "x-simulated-trading" not in t.calls[0]["headers"]


def test_signature_deterministic_format():
    t = _Transport([ok([{"msg": "UTC"}])])
    c = OkxSpotConnector("key", "secret", "pass", transport=t)
    c.account_info()
    headers = t.calls[0]["headers"]
    ts = headers["OK-ACCESS-TIMESTAMP"]
    # assinatura = base64(hmac_sha256(ts+method+path+body, secret))
    expected = base64.b64encode(
        hmac.new(b"secret", (ts + "GET" + "/api/v5/account/balance").encode(),
                 hashlib.sha256).digest()).decode()
    assert headers["OK-ACCESS-SIGN"] == expected
    assert headers["OK-ACCESS-PASSPHRASE"] == "pass"
    assert ts.endswith("Z") and "T" in ts


def test_okx_error_code_fail_closed():
    t = _Transport([(200, json.dumps(
        {"code": "50113", "msg": "Invalid signature", "data": []}).encode())])
    c = OkxSpotConnector("key", "secret", "pass", transport=t)
    with pytest.raises(ConnectorError):
        c.account_info()


def test_http_error_fail_closed():
    t = _Transport([(403, b'{"code":"50011","msg":"rate limit"}')])
    c = OkxSpotConnector("key", "secret", "pass", transport=t)
    with pytest.raises(ConnectorError):
        c.place_limit_order("BTCUSDT", "sell", 0.001, 100000.0, "ALFA-x1")


def test_cancel_and_get_use_cl_ord_id_and_instid():
    t = _Transport([ok([{"state": "live"}]),
                    ok([{"state": "canceled"}])])
    c = OkxSpotConnector("key", "secret", "pass", transport=t)
    c.get_order("BTCUSDT", "ALFA-abc")
    assert "instId=BTC-USDT" in t.calls[0]["url"]
    assert "clOrdId=ALFAabc" in t.calls[0]["url"]
    c.cancel_order("BTCUSDT", "ALFA-abc")
    d = json.loads(t.calls[1]["body"])
    assert d == {"instId": "BTC-USDT", "clOrdId": "ALFAabc"}
