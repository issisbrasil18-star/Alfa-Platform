import json
import time
import urllib.error
import urllib.request
import pytest

from backend.services.market.binance_public import (
    MarketDataError,
    MarketDataService,
    dataset_manifest,
)


class MockHTTPResponse:

    def __init__(self, data: bytes, status: int = 200):
        self._data = data
        self.status = status

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass


def test_fetch_candles_success_and_drops_open_candle(monkeypatch):
    raw_klines = [
        [
            1600000000000,
            "100.0",
            "105.0",
            "99.0",
            "104.0",
            "1000.0",
            1600000299999,
        ],
        [
            1600000300000,
            "104.0",
            "108.0",
            "103.0",
            "107.0",
            "1200.0",
            1600000599999,
        ],
        [
            1600000600000,
            "107.0",
            "110.0",
            "106.0",
            "109.0",
            "500.0",
        ],  # open candle (no close time)
    ]

    def mock_urlopen(req, timeout=None):
        return MockHTTPResponse(json.dumps(raw_klines).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    service = MarketDataService(ttl_seconds=60)
    candles = service.fetch_candles(symbol="BTCUSDT", interval="5m", limit=3)

    assert len(candles) == 2
    assert candles[0]["open_time"] == 1600000000000.0
    assert candles[0]["close"] == 104.0
    assert candles[0]["closed"] is True
    assert candles[1]["open_time"] == 1600000300000.0
    assert candles[1]["close"] == 107.0
    assert candles[1]["closed"] is True


def test_fetch_candles_cache_ttl(monkeypatch):
    raw_klines_1 = [
        [
            1600000000000,
            "100.0",
            "105.0",
            "99.0",
            "104.0",
            "1000.0",
            1600000299999,
        ],
        [
            1600000300000,
            "104.0",
            "108.0",
            "103.0",
            "107.0",
            "1200.0",
            1600000599999,
        ],
    ]
    raw_klines_2 = [
        [
            1600000000000,
            "100.0",
            "105.0",
            "99.0",
            "104.0",
            "1000.0",
            1600000299999,
        ],
        [
            1600000300000,
            "104.0",
            "108.0",
            "103.0",
            "108.0",
            "1300.0",
            1600000599999,
        ],
    ]

    call_count = 0

    def mock_urlopen(req, timeout=None):
        nonlocal call_count
        call_count += 1
        data = raw_klines_1 if call_count == 1 else raw_klines_2
        return MockHTTPResponse(json.dumps(data).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

    service = MarketDataService(ttl_seconds=0.2)

    c1 = service.fetch_candles("BTCUSDT", "5m", 2)
    assert call_count == 1

    c2 = service.fetch_candles("BTCUSDT", "5m", 2)
    assert call_count == 1

    time.sleep(0.25)

    c3 = service.fetch_candles("BTCUSDT", "5m", 2)
    assert call_count == 2


def test_market_data_error_on_bad_status(monkeypatch):
    def mock_urlopen_status(req, timeout=None):
        return MockHTTPResponse(b"Error", status=500)

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen_status)

    service = MarketDataService()
    with pytest.raises(MarketDataError):
        service.fetch_candles("BTCUSDT", "5m", 10)


def test_market_data_error_on_http_error(monkeypatch):
    def mock_urlopen_raise(req, timeout=None):
        raise urllib.error.HTTPError(
            req.full_url, 400, "Bad Request", {}, None
        )

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen_raise)

    service = MarketDataService()
    with pytest.raises(MarketDataError):
        service.fetch_candles("BTCUSDT", "5m", 10)


def test_dataset_manifest():
    candles = [
        {
            "open_time": 1000.0,
            "open": 10.0,
            "high": 12.0,
            "low": 9.0,
            "close": 11.0,
            "volume": 100.0,
            "closed": True,
        },
        {
            "open_time": 2000.0,
            "open": 11.0,
            "high": 13.0,
            "low": 10.0,
            "close": 12.0,
            "volume": 110.0,
            "closed": True,
        },
    ]

    h1 = dataset_manifest(candles)
    h2 = dataset_manifest(candles)

    assert h1 == h2
    assert isinstance(h1, str)
    assert len(h1) == 64

    candles_modified = [dict(c) for c in candles]
    candles_modified[0]["close"] = 11.5
    h3 = dataset_manifest(candles_modified)

    assert h1 != h3


# ------------------------------------------- fonte Coinbase (fallback BR)
import time as _time
from backend.services.market.coinbase_public import CoinbaseMarketService
from backend.services.market import market_service_from_env


class _Resp:
    def __init__(self, payload):
        self.payload, self.status = payload, 200

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_coinbase_fetch_drops_open_candle_and_orders_chronologically(monkeypatch):
    now = int(_time.time())
    closed_a = [now - 1200, 99.0, 101.0, 100.0, 100.5, 10.0]   # mais antigo
    closed_b = [now - 600, 100.0, 102.0, 100.5, 101.5, 11.0]   # mais recente
    forming = [now - 60, 101.0, 103.0, 101.5, 102.0, 5.0]      # em formação
    # Coinbase: newest-first
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda req, timeout=None: _Resp([forming, closed_b, closed_a]))
    svc = CoinbaseMarketService(ttl_seconds=60)
    candles = svc.fetch_candles("BTCUSDT", "5m", 10)
    assert len(candles) == 2 and all(c["closed"] for c in candles)
    assert candles[0]["close"] == 100.5 and candles[-1]["close"] == 101.5
    assert candles[0]["open_time"] < candles[1]["open_time"]
    # campo low/high/open/close mapeados nas posições do Coinbase
    assert candles[1]["low"] == 100.0 and candles[1]["high"] == 102.0


def test_coinbase_error_fail_closed(monkeypatch):
    class _Bad:
        status = 503
        def read(self):
            return b"{}"
    def _raise(req, timeout=None):
        raise urllib.error.HTTPError("url", 503, "unavailable", {}, None)
    monkeypatch.setattr(urllib.request, "urlopen", _raise)
    svc = CoinbaseMarketService()
    with pytest.raises(MarketDataError):
        svc.fetch_candles("BTCUSDT", "5m", 10)


def test_factory_default_is_binance():
    svc = market_service_from_env({})
    assert type(svc).__name__ == "MarketDataService"


def test_factory_coinbase_and_fail_closed_on_invalid():
    assert type(market_service_from_env(
        {"MARKET_DATA_SOURCE": "coinbase"})).__name__ == "CoinbaseMarketService"
    with pytest.raises(ValueError):
        market_service_from_env({"MARKET_DATA_SOURCE": "kraken"})
