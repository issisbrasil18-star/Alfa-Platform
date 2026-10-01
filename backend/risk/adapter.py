"""Adapter de delegação de risco. A autoridade vive em modules/qsx-aos
(risk.governor.RiskGovernor). Nenhuma lógica de risco é implementada aqui."""
import backend.bootstrap as bootstrap  # noqa: F401 — garante sys.path do core

from risk.governor import RiskGovernor  # noqa: F401
