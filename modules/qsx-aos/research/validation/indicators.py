"""QSX-AOS — RC 1.1: indicadores institucionais (dados públicos, RESEARCH_ONLY).

EMA, RSI, ADX, OBV e classificação de regime ADX/EMA — determinísticos,
puros, sem dependência de exchange. Candles fechados apenas.
"""


def ema(values, period):
    if not values or period <= 0:
        return []
    k = 2.0 / (period + 1.0)
    out = []
    prev = None
    for i, v in enumerate(values):
        v = float(v)
        prev = v if prev is None else v * k + prev * (1 - k)
        out.append(round(prev, 10))
    return out


def rsi(closes, period=14):
    if len(closes) < period + 1 or period <= 0:
        return []
    gains, losses = 0.0, 0.0
    for i in range(1, period + 1):
        delta = float(closes[i]) - float(closes[i - 1])
        gains += max(delta, 0.0)
        losses += max(-delta, 0.0)
    avg_gain, avg_loss = gains / period, losses / period
    out = []
    for i in range(period, len(closes)):
        if i > period:
            delta = float(closes[i]) - float(closes[i - 1])
            avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period
            avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period
        rs = avg_gain / avg_loss if avg_loss > 0 else float("inf")
        out.append(round(100.0 - 100.0 / (1.0 + rs), 10) if avg_loss > 0 else 100.0)
    return out


def obv(closes, volumes):
    out = [0.0]
    for i in range(1, len(closes)):
        direction = 1 if closes[i] > closes[i - 1] else (-1 if closes[i] < closes[i - 1] else 0)
        out.append(round(out[-1] + direction * float(volumes[i]), 10))
    return out


def adx(highs, lows, closes, period=14):
    """ADX simplificado (Wilder). Retorna lista alinhada aos closes."""
    n = len(closes)
    if n < period + 2:
        return []
    tr, plus_dm, minus_dm = [], [], []
    for i in range(1, n):
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                      abs(lows[i] - closes[i - 1])))
        up = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
    atr = sum(tr[:period]) / period
    pdi = sum(plus_dm[:period]) / atr if atr else 0.0
    mdi = sum(minus_dm[:period]) / atr if atr else 0.0
    out = []
    for i in range(period, n - 1):
        atr = (atr * (period - 1) + tr[i - 1]) / period
        pdi = (pdi * (period - 1) + plus_dm[i - 1]) / period
        mdi = (mdi * (period - 1) + minus_dm[i - 1]) / period
        denom = pdi + mdi
        dx = 100.0 * abs(pdi - mdi) / denom if denom > 0 else 0.0
        out.append(round(dx, 10))
    return out


def classify_regime(closes, highs=None, lows=None, adx_period=14,
                    ema_fast=9, ema_slow=21, adx_threshold=25.0):
    """Classificação de regime ADX/EMA: trending_up/trending_down/ranging."""
    highs = highs or closes
    lows = lows or closes
    dx = adx(highs, lows, closes, adx_period)
    e_fast, e_slow = ema(closes, ema_fast), ema(closes, ema_slow)
    if not dx or not e_fast or not e_slow:
        return "insufficient_data"
    trending = dx[-1] >= adx_threshold
    if not trending:
        return "ranging"
    return "trending_up" if e_fast[-1] > e_slow[-1] else "trending_down"
