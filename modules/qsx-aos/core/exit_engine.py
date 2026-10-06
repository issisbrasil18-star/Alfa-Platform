"""QSX-AOS Core — Exit Engine formal (P0-03).

Estados canônicos do round-trip:
    SIGNAL -> ENTRY_PENDING -> OPEN -> EXIT_TRIGGERED ->
    EXIT_PENDING -> CLOSED -> PNL_FINAL

Reasons canônicos de saída (enum fechado):
    STOP_LOSS, TAKE_PROFIT, INVALIDATION, MAX_HOLDING_TIME,
    MANUAL_EXIT, KILL_SWITCH, RISK_REDUCTION, BROKER_REJECT

Regras:
- Nenhuma transição fora de VALID_TRANSITIONS é aceita (fail-closed).
- Nenhum reason fora do enum é aceito (fail-closed).
- BROKER_REJECT devolve o ciclo a OPEN (a posição continua; o
  exit pode ser reavaliado no próximo ciclo).
- O engine é puro: valida e calcula; nunca executa, nunca chama
  exchange, nunca decide risco. É a máquina de estados do ciclo
  de vida de uma posição, consumida pelo Trading Plane.
"""

EXIT_STATES = (
    "SIGNAL",
    "ENTRY_PENDING",
    "OPEN",
    "EXIT_TRIGGERED",
    "EXIT_PENDING",
    "CLOSED",
    "PNL_FINAL",
)

# Transições válidas: só estas existem. Todo o resto é rejeitado.
VALID_TRANSITIONS = {
    "SIGNAL": frozenset({"ENTRY_PENDING"}),
    "ENTRY_PENDING": frozenset({"OPEN", "SIGNAL"}),      # ordem rejeitada -> volta
    "OPEN": frozenset({"EXIT_TRIGGERED"}),
    "EXIT_TRIGGERED": frozenset({"EXIT_PENDING", "OPEN"}),  # BROKER_REJECT -> OPEN
    "EXIT_PENDING": frozenset({"CLOSED", "OPEN"}),          # fill -> CLOSED; rejeição -> OPEN
    "CLOSED": frozenset({"PNL_FINAL"}),
    "PNL_FINAL": frozenset(),                               # terminal
}

# Enum fechado de reasons — nada fora disto pode aparecer num round-trip.
EXIT_REASONS = frozenset({
    "STOP_LOSS",          # preço tocou stop configurado
    "TAKE_PROFIT",        # preço tocou alvo configurado
    "INVALIDATION",       # tese invalidada (regime/tendência quebrou)
    "MAX_HOLDING_TIME",   # tempo máximo de posição excedido
    "MANUAL_EXIT",        # intervenção humana auditável
    "KILL_SWITCH",        # kill switch engajado — desmobiliza posição
    "RISK_REDUCTION",     # Risk Governor determinou redução
    "BROKER_REJECT",      # corretora recusou a ordem de saída
})

# Prefixos que o gerador de sinal produz -> reason canônico.
_REASON_PREFIX_MAP = (
    ("stop_loss", "STOP_LOSS"),
    ("take_profit", "TAKE_PROFIT"),
    ("trend_exit", "INVALIDATION"),
    ("max_holding", "MAX_HOLDING_TIME"),
    ("kill_switch", "KILL_SWITCH"),
    ("manual_exit", "MANUAL_EXIT"),
    ("risk_reduction", "RISK_REDUCTION"),
    ("broker_reject", "BROKER_REJECT"),
)


class ExitEngineError(Exception):
    """Transição inválida ou reason fora do enum — falha fechada."""


def normalize_reason(raw: str) -> str:
    """Converte o reason legível do gerador no enum canônico.

    Aceita o nome exato do enum ou os prefixos documentados.
    Qualquer outra coisa é erro (fail-closed): um reason
    desconhecido nunca pode atravessar esta fronteira.
    """
    if raw in EXIT_REASONS:
        return raw
    lowered = str(raw).lower()
    for prefix, code in _REASON_PREFIX_MAP:
        if lowered.startswith(prefix):
            return code
    raise ExitEngineError(f"exit_reason fora do enum: {raw!r}")


class ExitEngine:
    """Máquina de estados do ciclo de vida da posição.

    Não guarda estado de negócio — o Event Store continua sendo a
    fonte de verdade. O engine valida transições e emite o próximo
    estado; o chamador (Trading Plane) persiste o que decidir.
    """

    def __init__(self):
        self._states: dict[str, str] = {}   # correlation_id -> estado

    # ------------------------------------------------------------ estados
    def state_of(self, correlation_id: str) -> str:
        return self._states.get(correlation_id, "SIGNAL")

    def set_state(self, correlation_id: str, state: str) -> None:
        if state not in EXIT_STATES:
            raise ExitEngineError(f"estado fora do enum: {state!r}")
        self._states[correlation_id] = state

    def transition(self, correlation_id: str, to_state: str,
                   exit_reason: str | None = None) -> str:
        """Valida e aplica uma transição. Fail-closed em tudo.

        - Transição inválida -> ExitEngineError.
        - Entrada em OPEN/EXIT_* sem reason válido quando exigido.
        - BROKER_REJECT só pode devolver o ciclo a OPEN.
        """
        if to_state not in EXIT_STATES:
            raise ExitEngineError(f"estado fora do enum: {to_state!r}")
        current = self.state_of(correlation_id)
        if to_state not in VALID_TRANSITIONS[current]:
            raise ExitEngineError(
                f"transição inválida: {current} -> {to_state} "
                f"(correlation_id={correlation_id})")

        # sair de OPEN exige um reason canônico do enum
        if current == "OPEN" and to_state == "EXIT_TRIGGERED":
            if not exit_reason:
                raise ExitEngineError("EXIT_TRIGGERED exige exit_reason")
            normalize_reason(exit_reason)  # valida; fail-closed

        # fechar exige reason válido e canônico
        if to_state in ("EXIT_PENDING", "CLOSED"):
            if not exit_reason:
                raise ExitEngineError(f"{to_state} exige exit_reason")
            normalize_reason(exit_reason)

        # reason em transição sem motivo de saída é incoerente
        if exit_reason and current in ("SIGNAL", "ENTRY_PENDING"):
            raise ExitEngineError("entrada não carrega exit_reason")

        self._states[correlation_id] = to_state
        return to_state

    # ------------------------------------------------------------ helpers
    def broker_rejected(self, correlation_id: str) -> str:
        """Ordem de saída recusada pela corretora: ciclo volta a OPEN."""
        current = self.state_of(correlation_id)
        if current not in ("EXIT_TRIGGERED", "EXIT_PENDING"):
            raise ExitEngineError(
                f"BROKER_REJECT impossível no estado {current}")
        self._states[correlation_id] = "OPEN"
        return "OPEN"

    def is_terminal(self, correlation_id: str) -> bool:
        return self.state_of(correlation_id) == "PNL_FINAL"
