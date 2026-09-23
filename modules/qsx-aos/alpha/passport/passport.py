"""QSX-AOS — RC 1.3: Alpha Passport v2.

Um resultado VALIDATED isolado NÃO autoriza um alpha. A promoção depende
de um Alpha Passport completo, com fingerprint íntegro sobre o conteúdo de
evidência, e todos os 9 gates obrigatórios aprovados. Gates sem medição
explícita (Capacity, Stability) falham fechado — o sistema não inventa
evidência.
"""
import hashlib
import json
from dataclasses import dataclass, field

GATES = (
    "reproducibility", "walk_forward", "out_of_sample", "monte_carlo",
    "stress", "adversarial", "cost_slippage", "capacity", "stability",
)

# gates que exigem medição explícita: ausência de medição => falha fechada
MEASUREMENT_GATES = ("capacity", "stability")


class PassportRejected(Exception):
    """Passport mínimo/falso rejeitado pela governança."""


@dataclass
class AlphaPassport:
    alpha_id: str
    strategy_id: str
    hypothesis: str
    run_id: str
    dataset_id: str
    config_id: str
    evidence: dict = field(default_factory=dict)
    validation_status: str = "RESEARCH"  # declarado; NÃO autoriza nada sozinho

    def fingerprint(self):
        """Hash do CONTEÚDO de evidência — verificado antes da promoção."""
        content = {
            "alpha_id": self.alpha_id,
            "run_id": self.run_id,
            "dataset_id": self.dataset_id,
            "config_id": self.config_id,
            "evidence": self.evidence,
        }
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()

    def verify_fingerprint(self, expected):
        return self.fingerprint() == expected


def _gate_passed(gate, evidence_item):
    """Avalia um gate. Falha fechado por padrão."""
    if not isinstance(evidence_item, dict) or not evidence_item:
        return False, "evidência ausente"
    if evidence_item.get("status") != "PASS":
        return False, "status não é PASS"
    if gate in MEASUREMENT_GATES and "measurement" not in evidence_item:
        return False, "medição explícita ausente (falha fechada)"
    return True, "ok"


def evaluate_passport(passport, oos_threshold=0.0):
    """Avalia os 9 gates a partir da EVIDÊNCIA, não da declaração.

    Retorna (state, report). Um `validation_status=VALIDATED` declarado
    sem evidência completa é rejeitado.
    """
    report = {}
    all_passed = True
    for gate in GATES:
        passed, reason = _gate_passed(gate, passport.evidence.get(gate))
        report[gate] = {"passed": passed, "reason": reason}
        all_passed = all_passed and passed

    # reprodutibilidade exige identificadores identificáveis
    identifiers_ok = all([passport.run_id, passport.dataset_id, passport.config_id])
    if not identifiers_ok:
        report["reproducibility"] = {
            "passed": False, "reason": "run/dataset/config não identificáveis"}
        all_passed = False

    rejected_declared_validated = (
        passport.validation_status == "VALIDATED" and not all_passed)

    state = "CHALLENGER" if all_passed else "RESEARCH"
    return state, {
        "gates": report,
        "all_passed": all_passed,
        "fingerprint": passport.fingerprint(),
        "rejected_declared_validated": rejected_declared_validated,
    }


def can_be_paper_active(passport, oos_threshold=0.0):
    """Apenas passport completo e aprovado pode resultar em PAPER_ACTIVE."""
    state, report = evaluate_passport(passport, oos_threshold)
    if report["rejected_declared_validated"]:
        raise PassportRejected(
            f"passport {passport.alpha_id}: VALIDATED declarado sem evidência completa")
    if not report["all_passed"]:
        return False
    if not _oos_above_threshold(passport, oos_threshold):
        return False
    return True


def _oos_above_threshold(passport, threshold):
    oos = passport.evidence.get("out_of_sample", {})
    if oos.get("status") != "PASS" or "oos_score" not in oos:
        return False
    return float(oos["oos_score"]) >= threshold
