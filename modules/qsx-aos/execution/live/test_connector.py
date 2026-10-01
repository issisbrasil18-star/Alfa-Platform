"""Conector live — assinatura, idempotência e fail-closed (HTTP mockado)."""
import hashlib
import hmac
import json

import pytest

from execution.live.connector import (BinanceSpotConnector,
                                      ConnectorError, PROD_BASE, TESTNET_BASE)


def make(calls, testnet=True, key="k", secret="s"):
    def transport(method, url, headers, body):
        calls.append((method, url, headers, body))
        return 200, json.dumps({"ok": True, "url": url}).encode()
    return BinanceSpotConnector(key, secret, testnet=testnet, transport=transport)


def test_requires_credentials():
    with pytest.raises(ConnectorError):
        BinanceSpotConnector("", "", transport=lambda *a: (200, b"{}"))


def test_testnet_is_default_and_prod_is_explicit():
    calls = []
    assert make(calls).base_url == TESTNET_BASE
    assert make(calls, testnet=False).base_url == PROD_BASE


def test_signed_request_carries_hmac_and_timestamp():
    calls = []
    c = make(calls)
    c.place_limit_order("BTCUSDT", "BUY", 0.001, 50000, "cli-1")
    method, url, headers, body = calls[-1]
    assert method == "POST" and body
    text = body.decode()
    assert "newClientOrderId=cli-1" in text and "signature=" in text
    assert "timestamp=" in text and "recvWindow=5000" in text
    assert headers["X-MBX-APIKEY"] == "k"
    # assinatura determinística e verificável
    query = text[: text.rindex("&signature=")]
    expected = hmac.new(b"s", query.encode(), hashlib.sha256).hexdigest()
    assert text.endswith("signature=" + expected)


def test_get_order_uses_signed_query():
    calls = []
    make(calls).get_order("BTCUSDT", "cli-9")
    _, url, _, _ = calls[-1]
    assert "signature=" in url and "origClientOrderId=cli-9" in url


def test_http_error_raises_fail_closed():
    def transport(method, url, headers, body):
        return 400, json.dumps({"code": -2010, "msg": "insufficient balance"}).encode()
    c = BinanceSpotConnector("k", "s", transport=transport)
    with pytest.raises(ConnectorError):
        c.place_market_order("BTCUSDT", "BUY", 0.001, "cli-2")


def test_non_json_raises():
    c = BinanceSpotConnector("k", "s", transport=lambda *a: (200, b"<html>"))
    with pytest.raises(ConnectorError):
        c.ping()
