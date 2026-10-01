import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class MarketDataError(Exception):
    """Raised when fetching or parsing market data fails."""

    pass


def dataset_manifest(candles: list) -> str:
    """Generate deterministic sha256 hex over normalized candle content.

    Uses sorted keys and fixed float formatting (8 decimal places) for
    reproducibility.
    """
    normalized = []
    for c in candles:
        norm_c = {}
        for k in sorted(c.keys()):
            v = c[k]
            if isinstance(v, float):
                norm_c[k] = f"{v:.8f}"
            else:
                norm_c[k] = str(v)
        normalized.append(norm_c)
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class MarketDataService:
    """Service for fetching public Binance spot REST klines with TTL caching."""

    dataset_manifest = staticmethod(dataset_manifest)

    def __init__(self, ttl_seconds: float = 60.0):
        self.ttl_seconds = float(ttl_seconds)
        self._cache = {}

    def fetch_candles(
        self, symbol: str = "BTCUSDT", interval: str = "5m", limit: int = 100
    ) -> list[dict]:
        """Fetch closed candles from Binance public REST endpoint.

        Drops the last element returned by Binance (which is the currently open
        candle). Returns list of dicts with float values in chronological order.
        """
        cache_key = (str(symbol), str(interval), int(limit))
        now = time.time()

        if cache_key in self._cache:
            cached_time, cached_data = self._cache[cache_key]
            if now - cached_time < self.ttl_seconds:
                return [dict(c) for c in cached_data]

        params = urllib.parse.urlencode(
            {"symbol": symbol, "interval": interval, "limit": limit}
        )
        url = f"https://api.binance.com/api/v3/klines?{params}"

        req = urllib.request.Request(
            url, headers={"User-Agent": "AlfaPlatform/1.0"}
        )

        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                if resp.status != 200:
                    raise MarketDataError(
                        f"Binance returned status code {resp.status}"
                    )
                raw_data = resp.read().decode("utf-8")
                raw_klines = json.loads(raw_data)
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            raise MarketDataError(
                f"HTTP request error fetching market data: {e}"
            ) from e
        except (json.JSONDecodeError, ValueError, TypeError) as e:
            raise MarketDataError(
                f"Failed to parse Binance market response: {e}"
            ) from e
        except Exception as e:
            raise MarketDataError(
                f"Unexpected error fetching market data: {e}"
            ) from e

        if not isinstance(raw_klines, list):
            raise MarketDataError("Binance response is not a JSON list")

        # Binance returns the currently open candle as the LAST element.
        # Drop it so only closed candles are returned.
        closed_klines = raw_klines[:-1] if raw_klines else []

        candles = []
        for kline in closed_klines:
            try:
                candle = {
                    "open_time": float(kline[0]),
                    "open": float(kline[1]),
                    "high": float(kline[2]),
                    "low": float(kline[3]),
                    "close": float(kline[4]),
                    "volume": float(kline[5]),
                    "closed": True,
                }
                candles.append(candle)
            except (IndexError, ValueError, TypeError) as e:
                raise MarketDataError(
                    f"Malformed kline data in response: {kline}"
                ) from e

        self._cache[cache_key] = (now, [dict(c) for c in candles])
        return candles
