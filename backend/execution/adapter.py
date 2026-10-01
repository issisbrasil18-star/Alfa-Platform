"""Adapter de delegação de execução. A autoridade vive em modules/qsx-aos
(execution.paper.simulator — PAPER_ONLY). Nenhuma execução é implementada
aqui e nenhuma rota de exchange existe nesta camada."""
import backend.bootstrap as bootstrap  # noqa: F401

from execution.paper.simulator import ExecutionSimulator, L2OrderBook  # noqa: F401
