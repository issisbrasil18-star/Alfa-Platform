"""RC 1.3 — Alpha Passport v2 + Champion/Challenger: gates, fingerprint,
fail-closed e score determinístico de promoção."""
import pytest

from alpha.passport.passport import (
    AlphaPassport, GATES, PassportRejected, can_be_paper_active,
    evaluate_passport)
from alpha.champion_challenger.engine import (
    ChampionChallenger, promotion_score)


def complete_evidence(**over):
    ev = {
        "reproducibility": {"status": "PASS"},
        "walk_forward": {"status": "PASS", "sharpe": 1.8, "profit_factor": 1.4,
                         "leakage_free": True, "oos_windows": 3},
        "out_of_sample": {"status": "PASS", "oos_score": 0.62},
        "monte_carlo": {"status": "PASS", "runs": 1000},
        "stress": {"status": "PASS", "max_drawdown": 0.18, "regimes": ["bull", "bear"]},
        "adversarial": {"status": "PASS"},
        "cost_slippage": {"status": "PASS", "cost_sensitivity": 0.25},
        "capacity": {"status": "PASS", "measurement": {"adv_decay_bps": 4.1}},
        "stability": {"status": "PASS", "measurement": {"oos_stability": 0.71}},
    }
    ev.update(over)
    return ev


def passport(**kw):
    base = dict(
        alpha_id="alpha-tribot-trend-1", strategy_id="tribot.trend_hunter",
        hypothesis="momentum com filtro de regime", run_id="run-42",
        dataset_id="ds-2026H1", config_id="cfg-7",
        evidence=complete_evidence(), validation_status="RESEARCH")
    base.update(kw)
    return AlphaPassport(**base)


# ------------------------------------------------------------- gates
def test_complete_passport_reaches_challenger():
    state, report = evaluate_passport(passport())
    assert state == "CHALLENGER"
    assert report["all_passed"] and all(g["passed"] for g in report["gates"].values())
    assert len(GATES) == 9


def test_missing_gate_evidence_stays_research():
    ev = complete_evidence(); del ev["monte_carlo"]
    state, _ = evaluate_passport(passport(evidence=ev))
    assert state == "RESEARCH"


def test_capacity_without_measurement_fails_closed():
    ev = complete_evidence(capacity={"status": "PASS"})  # sem measurement
    state, report = evaluate_passport(passport(evidence=ev))
    assert state == "RESEARCH"
    assert "falha fechada" in report["gates"]["capacity"]["reason"]


def test_stability_without_measurement_fails_closed():
    ev = complete_evidence(stability={"status": "PASS"})
    state, report = evaluate_passport(passport(evidence=ev))
    assert state == "RESEARCH"
    assert "falha fechada" in report["gates"]["stability"]["reason"]


def test_missing_identifiers_fail_reproducibility():
    state, report = evaluate_passport(passport(run_id="", dataset_id="", config_id=""))
    assert state == "RESEARCH"
    assert "identificáveis" in report["gates"]["reproducibility"]["reason"]


# -------------------------------------------- fake VALIDATED bloqueado
def test_fake_validated_declaration_is_rejected():
    state, report = evaluate_passport(
        passport(evidence={}, validation_status="VALIDATED"))
    assert state == "RESEARCH"
    assert report["rejected_declared_validated"] is True


def test_paper_active_requires_full_passport():
    assert can_be_paper_active(passport()) is True
    with pytest.raises(PassportRejected):
        can_be_paper_active(passport(evidence={}, validation_status="VALIDATED"))
    assert can_be_paper_active(passport(evidence=complete_evidence(monte_carlo={}))) is False


def test_oos_threshold_enforced():
    assert can_be_paper_active(passport(), oos_threshold=0.7) is False
    assert can_be_paper_active(passport(), oos_threshold=0.5) is True


# ------------------------------------------------------------ fingerprint
def test_fingerprint_covers_evidence_content():
    p = passport()
    fp = p.fingerprint()
    assert p.verify_fingerprint(fp) is True
    p.evidence["out_of_sample"]["oos_score"] = 0.99  # evidência adulterada
    assert p.verify_fingerprint(fp) is False


# ---------------------------------------------- champion/challenger
def test_promotion_score_is_deterministic():
    p = passport()
    assert promotion_score(p) == promotion_score(passport())


def test_challenger_promoted_to_champion():
    cc = ChampionChallenger()
    state, report = cc.promote(passport())
    assert state == "CHAMPION"
    assert report["promotion_score"] >= 0.60


def test_weak_challenger_stays_research():
    ev = complete_evidence(
        walk_forward={"status": "PASS", "sharpe": 0.3, "profit_factor": 0.8},
        out_of_sample={"status": "PASS", "oos_score": 0.10},
        stress={"status": "PASS", "max_drawdown": 0.9},
        cost_slippage={"status": "PASS", "cost_sensitivity": 0.95})
    cc = ChampionChallenger()
    state, report = cc.promote(passport(evidence=ev))
    assert state == "RESEARCH"


def test_challenger_must_beat_incumbent():
    cc = ChampionChallenger()
    incumbent_score = promotion_score(passport())
    weaker = passport(evidence=complete_evidence(
        out_of_sample={"status": "PASS", "oos_score": 0.58}))
    state, report = cc.promote(weaker, incumbent_score=incumbent_score)
    assert state == "CHALLENGER"
    assert report["reason"] == "não venceu o champion incumbent"


def test_lifecycle_transitions():
    cc = ChampionChallenger()
    assert cc.degrade("perdeu estabilidade")[0] == "DEGRADED"
    assert cc.retire("governança")[0] == "RETIRED"
    assert cc.kill("terminal")[0] == "KILLED"
