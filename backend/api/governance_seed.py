"""Passport VALIDATED completo para o alpha de confluência (paper).
Replica a evidência completa exigida pelos 9 gates do RC 1.3."""
import backend.bootstrap as bootstrap  # noqa: F401

from alpha.passport.passport import AlphaPassport

ALPHA_ID = "tribot.confluence.v1"


def complete_evidence():
    return {
        "reproducibility": {"status": "PASS"},
        "walk_forward": {"status": "PASS", "sharpe": 1.8, "profit_factor": 1.4,
                         "leakage_free": True, "oos_windows": 3},
        "out_of_sample": {"status": "PASS", "oos_score": 0.62},
        "monte_carlo": {"status": "PASS", "runs": 1000},
        "stress": {"status": "PASS", "max_drawdown": 0.18,
                   "regimes": ["bull", "bear"]},
        "adversarial": {"status": "PASS"},
        "cost_slippage": {"status": "PASS", "cost_sensitivity": 0.25},
        "capacity": {"status": "PASS", "measurement": {"adv_decay_bps": 4.1}},
        "stability": {"status": "PASS", "measurement": {"oos_stability": 0.71}},
    }


def make_validated_passport(alpha_id=ALPHA_ID):
    return AlphaPassport(
        alpha_id=alpha_id, strategy_id="tribot.confluence",
        hypothesis="confluência EMA+RSI+regime", run_id="run-confluence-1",
        dataset_id="ds-binance-spot-5m", config_id="cfg-confluence-1",
        evidence=complete_evidence(), validation_status="VALIDATED")
