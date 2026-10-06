"""P0-03 — Exit Engine formal: estados, transições e reasons canônicos."""
import pytest

from core.exit_engine import (EXIT_REASONS, EXIT_STATES, ExitEngine,
                              ExitEngineError, normalize_reason)


# ------------------------------------------------------------ enum fechado
def test_exit_states_complete():
    assert EXIT_STATES == ("SIGNAL", "ENTRY_PENDING", "OPEN",
                           "EXIT_TRIGGERED", "EXIT_PENDING", "CLOSED",
                           "PNL_FINAL")


def test_all_eight_reasons_in_enum():
    assert EXIT_REASONS == {
        "STOP_LOSS", "TAKE_PROFIT", "INVALIDATION", "MAX_HOLDING_TIME",
        "MANUAL_EXIT", "KILL_SWITCH", "RISK_REDUCTION", "BROKER_REJECT"}


def test_normalize_reason_exact_and_prefixes():
    assert normalize_reason("STOP_LOSS") == "STOP_LOSS"
    assert normalize_reason("stop_loss: 97 <= 100") == "STOP_LOSS"
    assert normalize_reason("take_profit: x") == "TAKE_PROFIT"
    assert normalize_reason("trend_exit: regime") == "INVALIDATION"
    assert normalize_reason("max_holding: old") == "MAX_HOLDING_TIME"


def test_normalize_reason_unknown_fails_closed():
    with pytest.raises(ExitEngineError):
        normalize_reason("gut_feeling")
    with pytest.raises(ExitEngineError):
        normalize_reason("ai_decided")
    with pytest.raises(ExitEngineError):
        normalize_reason("")


# -------------------------------------------------------- transições
def _opened(eng, cid="c1"):
    eng.transition(cid, "ENTRY_PENDING")
    eng.transition(cid, "OPEN")
    return eng


def test_valid_lifecycle_round_trip():
    eng = ExitEngine()
    cid = "rt1"
    eng.transition(cid, "ENTRY_PENDING")
    eng.transition(cid, "OPEN")
    eng.transition(cid, "EXIT_TRIGGERED", exit_reason="STOP_LOSS")
    eng.transition(cid, "EXIT_PENDING", exit_reason="STOP_LOSS")
    eng.transition(cid, "CLOSED", exit_reason="STOP_LOSS")
    eng.transition(cid, "PNL_FINAL")
    assert eng.is_terminal(cid)


def test_invalid_transitions_rejected():
    eng = ExitEngine()
    with pytest.raises(ExitEngineError):
        eng.transition("x", "OPEN")          # SIGNAL -> OPEN direto: não
    with pytest.raises(ExitEngineError):
        eng.transition("x", "PNL_FINAL")     # SIGNAL -> PNL_FINAL: não
    eng.transition("x", "ENTRY_PENDING")
    eng.transition("x", "OPEN")
    with pytest.raises(ExitEngineError):
        eng.transition("x", "PNL_FINAL")     # OPEN -> PNL_FINAL: não
    with pytest.raises(ExitEngineError):
        eng.transition("x", "CLOSED")       # OPEN -> CLOSED sem saída: não


def test_exit_requires_reason_from_enum():
    eng = _opened(ExitEngine())
    with pytest.raises(ExitEngineError):
        eng.transition("c1", "EXIT_TRIGGERED")               # sem reason
    with pytest.raises(ExitEngineError):
        eng.transition("c1", "EXIT_TRIGGERED", exit_reason="hunch")
    eng.transition("c1", "EXIT_TRIGGERED", exit_reason="KILL_SWITCH")


def test_entry_never_carries_exit_reason():
    eng = ExitEngine()
    with pytest.raises(ExitEngineError):
        eng.transition("e1", "ENTRY_PENDING", exit_reason="STOP_LOSS")


def test_broker_reject_returns_cycle_to_open():
    eng = _opened(ExitEngine(), "br1")
    eng.transition("br1", "EXIT_TRIGGERED", exit_reason="STOP_LOSS")
    assert eng.broker_rejected("br1") == "OPEN"
    # posição continua: nova tentativa de saída é válida
    eng.transition("br1", "EXIT_TRIGGERED", exit_reason="STOP_LOSS")
    assert eng.state_of("br1") == "EXIT_TRIGGERED"


def test_broker_reject_impossible_when_not_exiting():
    with pytest.raises(ExitEngineError):
        ExitEngine().broker_rejected("never-opened")


def test_unknown_state_fails_closed():
    eng = ExitEngine()
    with pytest.raises(ExitEngineError):
        eng.set_state("x", "HALUCINATED")
    with pytest.raises(ExitEngineError):
        eng.transition("x", "CLOSED", exit_reason="STOP_LOSS")


def test_operational_reasons_are_first_class():
    eng = _opened(ExitEngine(), "k1")
    for reason in ("MANUAL_EXIT", "KILL_SWITCH", "RISK_REDUCTION"):
        e2 = ExitEngine()
        e2.transition("k", "ENTRY_PENDING"); e2.transition("k", "OPEN")
        e2.transition("k", "EXIT_TRIGGERED", exit_reason=reason)
        e2.transition("k", "EXIT_PENDING", exit_reason=reason)
        e2.transition("k", "CLOSED", exit_reason=reason)
        assert e2.state_of("k") == "CLOSED"
    assert eng.state_of("k1") == "OPEN"
