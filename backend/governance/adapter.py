"""Adapter de delegação de governança. A autoridade vive em modules/qsx-aos
(alpha.registry / alpha.passport). Nenhuma decisão de ciclo de vida de alpha
é implementada aqui."""
import backend.bootstrap as bootstrap  # noqa: F401

from alpha.passport.passport import AlphaPassport, can_be_paper_active  # noqa: F401
from alpha.registry import AlphaRegistry  # noqa: F401
