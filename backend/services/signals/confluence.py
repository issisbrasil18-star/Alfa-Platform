import hashlib
import backend.bootstrap as bootstrap

bootstrap.bootstrap()

from research.validation.indicators import classify_regime, ema, rsi


class ConfluenceSignalGenerator:
    """RESEARCH signal generator based on regime, EMA, and RSI confluence.

    Never connects to live exchanges or places orders. Calculates signal
    strength in [0, 1] with zero quantity.
    """

    def __init__(self, symbol: str = "BTCUSDT"):
        self.symbol = str(symbol)
        self.last_reason = None

    def build(self, candles: list) -> dict | None:
        """Evaluate confluence rules on closed candle series.

        Requires at least 30 closed candles. Returns signal dict on buy trigger,
        else None (setting last_reason).
        """
        if not candles or len(candles) < 30:
            self.last_reason = (
                f"Insufficient candles: got {len(candles) if candles else 0}, need >= 30"
            )
            return None

        closes = [float(c["close"]) for c in candles]
        highs = [float(c["high"]) for c in candles]
        lows = [float(c["low"]) for c in candles]

        regime = classify_regime(closes, highs=highs, lows=lows)

        if regime != "trending_up":
            self.last_reason = f"Regime is '{regime}', expected 'trending_up'"
            return None

        ema21 = ema(closes, 21)
        if not ema21 or closes[-1] <= ema21[-1]:
            self.last_reason = (
                f"Close ({closes[-1]}) not above EMA21 ({ema21[-1] if ema21 else 'N/A'})"
            )
            return None

        rsi14 = rsi(closes, period=14)
        if not rsi14 or not (50.0 <= rsi14[-1] <= 70.0):
            self.last_reason = (
                f"RSI ({rsi14[-1] if rsi14 else 'N/A'}) not in range [50, 70]"
            )
            return None

        # All rules satisfied
        self.last_reason = None

        last_3 = candles[-3:]
        raw_str = "|".join(
            f"{float(c['open']):.8f}:{float(c['high']):.8f}:{float(c['low']):.8f}:{float(c['close']):.8f}:{float(c['volume']):.8f}"
            for c in last_3
        )
        signal_id = hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

        # Strength: normalized RSI distance within [50, 70] mapped to [0.0, 1.0]
        rsi_val = float(rsi14[-1])
        strength = round(max(0.0, min(1.0, (rsi_val - 50.0) / 20.0)), 4)

        return {
            "alpha_id": "tribot.confluence.v1",
            "signal_id": signal_id,
            "instrument": self.symbol,
            "side": "buy",
            "strength": float(strength),
            "qty": 0.0,
        }
