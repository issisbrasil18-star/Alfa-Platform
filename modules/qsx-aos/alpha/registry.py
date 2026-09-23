"""QSX-AOS — AlphaRegistry (RC 0.7/1.0).

Governança: PAPER_ACTIVE exige passport validado COMPLETO (AlphaPassport
v2, 9 gates). O alpha ativo é determinado por lifecycle == PAPER_ACTIVE;
validation_status permanece campo separado (fix do bug do RC 1.0).
O registro nunca promove por suporte adversarial isolado.
"""
from alpha.passport.passport import can_be_paper_active


class AlphaRecord:
    def __init__(self, passport):
        self.passport = passport
        self.validation_status = passport.validation_status  # campo separado
        self.lifecycle = self._initial_lifecycle()

    def _initial_lifecycle(self):
        try:
            if can_be_paper_active(self.passport):
                return "PAPER_ACTIVE"
        except Exception:
            pass
        return "RESEARCH"

    @property
    def is_active(self):
        return self.lifecycle == "PAPER_ACTIVE"


class AlphaRegistry:
    def __init__(self):
        self._records = {}

    def register(self, passport):
        record = AlphaRecord(passport)
        self._records[passport.alpha_id] = record
        return record

    def get(self, alpha_id):
        return self._records.get(alpha_id)

    def active_alphas(self):
        return [r for r in self._records.values() if r.is_active]
