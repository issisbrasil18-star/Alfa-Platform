import hashlib
import backend.bootstrap as bootstrap

bootstrap.bootstrap()

from research.validation.indicators import classify_regime, ema, rsi


class ConfluenceSignalGenerator:
    """RESEARCH signal generator based on regime, EMA, and RSI confluence.

    Never connects to live exchanges or places orders. Calculates signal
    strength in [0, 1] with zero quantity.

    Exits (round-trips): `build_exit` avalia regras de saída determinísticas
    sobre a posição atual — stop-loss, take-profit e quebra de tendência,
    nesta prioridade. A venda fecha a posição inteira; o sizing é do engine.
    """

    def __init__(self, symbol: str = "BTCUSDT", stop_loss_pct: float = 2.0,
                 take_profit_pct: float = 4.0,
                 max_holding_time_ms: float | None = 6 * 3600 * 1000):
        self.symbol = str(symbol)
        self.stop_loss_pct = float(stop_loss_pct)
        self.take_profit_pct = float(take_profit_pct)
        # P0-03: tempo máximo de posição (None desabilita; default 6h)
        self.max_holding_time_ms = (
            None if max_holding_time_ms is None else float(max_holding_time_ms))
        self.last_reason = None

    # ------------------------------------------------------------ exits
    def build_exit(self, candles: list, position_qty: float,
                   entry_vwap: float | None,
                   entry_ts_ms: float | None = None,
                   now_ts_ms: float | None = None) -> dict | None:
        """Saída determinística quando há posição aberta.

        Prioridade: stop-loss > take-profit > quebra de tendência >
        tempo máximo de posição (P0-03). Requer posição > 0 e VWAP de
        entrada conhecida; sem VWAP não há stop/take (fail-closed:
        segura até a quebra de tendência ou MAX_HOLDING_TIME).
        """
        if position_qty is None or float(position_qty) <= 0:
            self.last_reason = "no open position"
            return None
        if not candles or len(candles) < 30:
            self.last_reason = (
                f"Insufficient candles: got {len(candles) if candles else 0}, need >= 30"
            )
            return None

        closes = [float(c["close"]) for c in candles]
        highs = [float(c["high"]) for c in candles]
        lows = [float(c["low"]) for c in candles]
        last = closes[-1]
        reason = None

        if entry_vwap and float(entry_vwap) > 0:
            vwap = float(entry_vwap)
            if last <= vwap * (1.0 - self.stop_loss_pct / 100.0):
                reason = f"stop_loss: {last} <= {vwap} x (1 - {self.stop_loss_pct}%)"
            elif last >= vwap * (1.0 + self.take_profit_pct / 100.0):
                reason = f"take_profit: {last} >= {vwap} x (1 + {self.take_profit_pct}%)"

        if reason is None:
            regime = classify_regime(closes, highs=highs, lows=lows)
            ema21 = ema(closes, 21)
            if regime != "trending_up":
                reason = f"trend_exit: regime is '{regime}'"
            elif ema21 and last < ema21[-1]:
                reason = f"trend_exit: close {last} < EMA21 {ema21[-1]}"

        # P0-03: MAX_HOLDING_TIME — a tese não pode viver para sempre
        if reason is None and self.max_holding_time_ms is not None:
            age_ms = (float(now_ts_ms) - float(entry_ts_ms)
                      if entry_ts_ms is not None and now_ts_ms is not None
                      else None)
            if age_ms is not None and age_ms >= self.max_holding_time_ms:
                reason = (f"max_holding: position age {age_ms:.0f}ms "
                          f">= {self.max_holding_time_ms:.0f}ms")

        if reason is None:
            self.last_reason = "hold: no exit rule triggered"
            return None

        self.last_reason = None
        last_3 = candles[-3:]
        raw_str = "|".join(
            f"{float(c['open']):.8f}:{float(c['high']):.8f}:{float(c['low']):.8f}:{float(c['close']):.8f}:{float(c['volume']):.8f}"
            for c in last_3
        ) + f"|exit|{reason}|{float(entry_vwap or 0):.8f}"
        signal_id = hashlib.sha256(raw_str.encode("utf-8")).hexdigest()

        from core.exit_engine import normalize_reason  # enum canônico P0-03

        return {
            "alpha_id": "tribot.confluence.v1",
            "signal_id": signal_id,
            "instrument": self.symbol,
            "side": "sell",
            "strength": 1.0,
            "qty": 0.0,
            "exit_reason": reason,
            "exit_reason_code": normalize_reason(reason),  # enum fechado
            "exit_state": "EXIT_TRIGGERED",  # P0-03
        }

    def build(self, candles: list) -> dict | None:
        """Evaluate confluence rules on closed candle series.

        Requires at least 30 closed candles. Returns signal dict on buy trigger,
        else None (setting last_reason).

        G0/T3: entrada SEM plano de saída determinístico é proibida —
        um alpha sem stop/take configurado nunca emite sinal
        (EXIT_PLAN_REQUIRED, fail-closed).
        """
        if self.stop_loss_pct <= 0 or self.take_profit_pct <= 0:
            self.last_reason = (
                "EXIT_PLAN_REQUIRED: entrada exige plano de saída determinístico "
                "(stop_loss_pct > 0 e take_profit_pct > 0)")
            return None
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
