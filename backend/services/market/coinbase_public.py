"""Fonte alternativa de klines públicos: Coinbase Exchange (REST público).

Mesmo contrato do binance_public: só candle fechado, cache TTL,
MarketDataError em qualquer falha, valores float em ordem cronológica.

Motivação: api.binance.com responde HTTP 451 (bloqueio geográfico) a
partir do Brasil; api.exchange.coinbase.com atende normalmente.
"""
import json
import time
import urllib.error
import urllib.request

from backend.services.market.binance_public import MarketDataError

GRANULARITY = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600}


def _coinbase_symbol(symbol: str) -> str:
    """BTCUSDT -> BTC-USDT (formato de produto do Coinbase Exchange)."""
    s = str(symbol).upper()
    for base in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        if s == base:
            return f"{base[:-4]}-USDT"
    raise MarketDataError(f"símbolo não suportado na fonte coinbase: {symbol}")


class CoinbaseMarketService:
    """Klines públicos do Coinbase Exchange com cache TTL."""

    dataset_manifest = None  # herda via __init__ abaixo

    def __init__(self, ttl_seconds: float = 60.0):
        from backend.services.market.binance_public import dataset_manifest
        self.ttl_seconds = float(ttl_seconds)
        self._cache = {}
        self.dataset_manifest = staticmethod(dataset_manifest)

    def fetch_candles(
        self, symbol: str = "BTCUSDT", interval: str = "5m", limit: int = 100
    ) -> list[dict]:
        """Candles fechados em ordem cronológica.

        O Coinbase retorna newest-first e INCLUI o candle em formação
        como primeiro elemento; ele é descartado (mesma semântica do
        binance_public: só candle fechado).
        """
        cache_key = (str(symbol), str(interval), int(limit))
        now = time.time()
        if cache_key in self._cache:
            cached_time, cached_data = self._cache[cache_key]
            if now - cached_time < self.ttl_seconds:
                return [dict(c) for c in cached_data]

        gran = GRANULARITY.get(str(interval))
        if not gran:
            raise MarketDataError(f"intervalo não suportado: {interval}")

        # Coinbase limita a 300 candles por chamada
        effective_limit = max(1, min(int(limit) + 1, 300))
        url = (f"https://api.exchange.coinbase.com/products/"
               f"{_coinbase_symbol(symbol)}/candles"
               f"?granularity={gran}")
        req = urllib.request.Request(url, headers={
            "User-Agent": "AlfaPlatform/1.0"})

        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                if resp.status != 200:
                    raise MarketDataError(
                        f"Coinbase returned status code {resp.status}")
                raw = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            raise MarketDataError(
                f"HTTP request error fetching market data: {e}") from e
        except (json.JSONDecodeError, ValueError, TypeError) as e:
            raise MarketDataError(
                f"Failed to parse Coinbase market response: {e}") from e

        if not isinstance(raw, list):
            raise MarketDataError("Coinbase response is not a JSON list")

        # cada item: [time(s), low, high, open, close, volume], newest-first
        candles = []
        for item in raw:
            try:
                start_s = int(item[0])
                is_open = start_s + gran > int(time.time())
                if is_open:
                    continue  # candle em formação: descartado
                candles.append({
                    "open_time": float(start_s * 1000),
                    "open": float(item[3]),
                    "high": float(item[2]),
                    "low": float(item[1]),
                    "close": float(item[4]),
                    "volume": float(item[5]),
                    "closed": True,
                })
            except (IndexError, ValueError, TypeError) as e:
                raise MarketDataError(
                    f"Malformed candle data in response: {item}") from e

        # newest-first -> cronológico
        candles.reverse()
        candles = candles[-int(limit):]

        self._cache[cache_key] = (now, [dict(c) for c in candles])
        return candles
