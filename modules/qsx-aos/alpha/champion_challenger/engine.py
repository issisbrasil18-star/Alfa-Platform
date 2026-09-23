"""QSX-AOS — RC 1.3: Champion/Challenger + gate de promoção.

Estados: RESEARCH -> CHALLENGER -> CHAMPION; DEGRADED; RETIRED; KILLED.
A comparação usa score determinístico ajustado a OOS, Sharpe, Profit
Factor, drawdown e sensibilidade a custos — nunca só PnL nem 'a melhor
das N combinações'.
"""
from alpha.passport.passport import evaluate_passport

STATES = ("RESEARCH", "CHALLENGER", "CHAMPION", "DEGRADED", "RETIRED", "KILLED")

# pesos determinísticos do score de promoção (soma 1.0)
_WEIGHTS = {
    "oos": 0.35, "sharpe": 0.25, "profit_factor": 0.20,
    "drawdown": 0.10, "cost_sensitivity": 0.10,
}


def promotion_score(passport):
    """Score determinístico de promoção. Requer evidência completa."""
    oos = float(passport.evidence["out_of_sample"]["oos_score"])
    wf = passport.evidence["walk_forward"]
    sharpe = float(wf["sharpe"])
    pf = float(wf["profit_factor"])
    dd = float(passport.evidence["stress"]["max_drawdown"])
    cost = float(passport.evidence["cost_slippage"]["cost_sensitivity"])
    score = (
        oos * _WEIGHTS["oos"]
        + min(max(sharpe, 0.0), 3.0) / 3.0 * _WEIGHTS["sharpe"]
        + min(max(pf, 0.0), 2.0) / 2.0 * _WEIGHTS["profit_factor"]
        + (1.0 - min(max(dd, 0.0), 1.0)) * _WEIGHTS["drawdown"]
        + (1.0 - min(max(cost, 0.0), 1.0)) * _WEIGHTS["cost_sensitivity"]
    )
    return round(score, 6)


class ChampionChallenger:
    """Máquina de estados de governança de alphas (RC 1.3)."""

    def classify(self, passport, oos_threshold=0.0):
        state, report = evaluate_passport(passport, oos_threshold)
        return state, report

    def promote(self, challenger, incumbent_score=None, promotion_threshold=0.60,
                oos_threshold=0.0):
        """CHALLENGER vira CHAMPION somente se todos os gates aprovam e o
        score determinístico vence o gate de promoção (e o incumbent)."""
        state, report = self.classify(challenger, oos_threshold)
        if state != "CHALLENGER":
            return "RESEARCH", report
        score = promotion_score(challenger)
        if score < promotion_threshold:
            report["promotion_score"] = score
            report["reason"] = "abaixo do gate de promoção"
            return "RESEARCH", report
        if incumbent_score is not None and score <= incumbent_score:
            report["promotion_score"] = score
            report["incumbent_score"] = incumbent_score
            report["reason"] = "não venceu o champion incumbent"
            return "CHALLENGER", report
        report["promotion_score"] = score
        return "CHAMPION", report

    def degrade(self, reason=""):
        """Alpha perde condições operacionais."""
        return "DEGRADED", {"reason": reason}

    def retire(self, reason=""):
        """Removido por governança."""
        return "RETIRED", {"reason": reason}

    def kill(self, reason=""):
        """Estado terminal futuro da camada de governance."""
        return "KILLED", {"reason": reason}
