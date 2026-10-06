"""Suíte unitária da ExecutionAuthorization (P0-01).

A autorização é a barreira central: o executor só executa com token
válido, assinado sobre a decisão do Risk Governor, expirável e ligado
a signal_id/risk_decision_id — exatamente como pedido na auditoria.
"""
import pytest

from execution.live.authorization import (AuthorizationError,
                                          ExecutionAuthorization,
                                          DEFAULT_TTL_SECONDS)

BASE = dict(signing_key="k", correlation_id="c1", signal_id="s1",
            risk_decision_id="r1", symbol="BTCUSDT", side="BUY",
            qty=0.001, mode="DEMO", decision_payload={"approved": True})


def test_issue_and_verify_roundtrip():
    tok = ExecutionAuthorization.issue(**BASE)
    p = ExecutionAuthorization.verify(tok, signing_key="k")
    assert p["signal_id"] == "s1" and p["risk_decision_id"] == "r1"
    assert p["correlation_id"] == "c1"
    assert p["system_version"] and p["decision_hash"]
    assert p["expires_at_ms"] - p["issued_at_ms"] == DEFAULT_TTL_SECONDS * 1000


def test_decision_hash_is_deterministic_and_binding():
    t1 = ExecutionAuthorization.issue(**BASE)
    t2 = ExecutionAuthorization.issue(**BASE)
    p1, p2 = (ExecutionAuthorization.verify(t, signing_key="k")
              for t in (t1, t2))
    assert p1["decision_hash"] == p2["decision_hash"]  # determinístico
    other = ExecutionAuthorization.issue(**{**BASE,
                                             "decision_payload": {"x": 1}})
    assert (ExecutionAuthorization.verify(other, signing_key="k")
            ["decision_hash"]) != p1["decision_hash"]  # liga à decisão


def test_expired_token_rejected():
    tok = ExecutionAuthorization.issue(now_ms=1_000, ttl_seconds=60, **BASE)
    with pytest.raises(AuthorizationError, match="EXPIRED"):
        ExecutionAuthorization.verify(tok, signing_key="k", now_ms=61_001)


def test_tampered_token_rejected():
    tok = ExecutionAuthorization.issue(**BASE)
    with pytest.raises(AuthorizationError, match="TAMPERED"):
        ExecutionAuthorization.verify(tok[:-1] + ("0" if tok[-1] != "0"
                                                  else "1"), signing_key="k")
    with pytest.raises(AuthorizationError, match="TAMPERED"):
        ExecutionAuthorization.verify(tok, signing_key="wrong")


def test_missing_or_malformed_token_is_execution_auth_required():
    for bad in (None, "", "no-dot", 12345):
        with pytest.raises(AuthorizationError, match="REQUIRED"):
            ExecutionAuthorization.verify(bad, signing_key="k")


def test_mode_mismatch_and_invalid_mode():
    tok = ExecutionAuthorization.issue(**BASE)
    with pytest.raises(AuthorizationError, match="MODE_MISMATCH"):
        ExecutionAuthorization.verify(tok, signing_key="k",
                                      expected_mode="LIVE")
    with pytest.raises(AuthorizationError, match="modo inválido"):
        ExecutionAuthorization.issue(**{**BASE, "mode": "REAL"})


def test_order_binding_mismatch_rejected():
    tok = ExecutionAuthorization.issue(**BASE)
    good = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001}
    assert ExecutionAuthorization.verify(tok, signing_key="k",
                                          order=good)
    for divergent in (
            {"symbol": "ETHUSDT", "side": "BUY", "qty": 0.001},
            {"symbol": "BTCUSDT", "side": "SELL", "qty": 0.001},
            {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.002}):
        with pytest.raises(AuthorizationError, match="ORDER_MISMATCH"):
            ExecutionAuthorization.verify(tok, signing_key="k",
                                          order=divergent)


def test_price_limit_enforced_when_set():
    tok = ExecutionAuthorization.issue(price_limit=50_000.0, **BASE)
    ExecutionAuthorization.verify(tok, signing_key="k",
        order={"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
               "price": 50_000.0})  # dentro do limite: ok
    with pytest.raises(AuthorizationError, match="PRICE_LIMIT"):
        ExecutionAuthorization.verify(tok, signing_key="k",
            order={"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
                   "price": 50_100.0})


def test_missing_signing_key_fails_closed():
    with pytest.raises(AuthorizationError, match="chave"):
        ExecutionAuthorization.issue(**{**BASE, "signing_key": ""})
    tok = ExecutionAuthorization.issue(**BASE)
    with pytest.raises(AuthorizationError):
        ExecutionAuthorization.verify(tok, signing_key=None)  # type: ignore
