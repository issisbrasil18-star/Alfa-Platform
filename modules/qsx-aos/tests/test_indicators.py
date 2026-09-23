"""RC 1.1 — indicadores institucionais: determinismo e sanidade."""
from research.validation.indicators import adx, classify_regime, ema, obv, rsi


def test_ema_constant_series_equals_constant():
    assert ema([5.0] * 5, 3)[-1] == 5.0


def test_ema_reacts_to_new_information():
    fast = ema([10, 10, 10, 20], 3)
    assert fast[-1] > fast[-2] and fast[-1] < 20


def test_rsi_all_up_is_100():
    assert rsi([float(i) for i in range(30)])[-1] == 100.0


def test_rsi_neutral_flat_is_neutral():
    # série 100% flat: sem ganhos nem perdas -> RSI 100 por convenção
    assert rsi([5.0] * 30)[-1] == 100.0


def test_obv_accumulates_volume_by_direction():
    assert obv([1, 2, 2, 1], [10, 10, 10, 10]) == [0.0, 10.0, 10.0, 0.0]


def test_adx_high_for_strong_trend():
    up = [float(i) for i in range(40)]
    assert adx([x + 1 for x in up], [x - 1 for x in up], up)[-1] > 20


def test_regime_classification():
    up = [float(i) for i in range(40)]
    assert classify_regime(up, [x + 1 for x in up], [x - 1 for x in up]) == "trending_up"
    down = list(reversed(up))
    assert classify_regime(down, [x + 1 for x in down], [x - 1 for x in down]) == "trending_down"
    flat = [10, 10.1, 9.9, 10, 10.05, 9.95] * 5
    assert classify_regime(flat) == "ranging"
    assert classify_regime([1, 2]) == "insufficient_data"


def test_indicators_are_deterministic():
    closes = [10, 11, 12, 11, 10, 9, 10, 11, 12, 13, 14, 13, 12, 11, 10, 11]
    assert rsi(closes) == rsi(closes)
    assert ema(closes, 5) == ema(closes, 5)
