"""ExecutionAuthorization — P0-01 do Plano de Fechamento (docs/P0_CLOSURE_PLAN.md).

O executor só despacha ordem com uma autorização VÁLIDA: assinada (HMAC),
expirável e vinculada a correlation_id, signal_id, risk_decision_id, símbolo,
lado, quantidade, limite de preço, modo (PAPER/DEMO/LIVE) e versão do
sistema. Chamada direta sem token = EXECUTION_AUTH_REQUIRED (fail-closed).

Assim, mesmo que alguém consiga invocar o executor, não executa nada:
a assinatura só existe se o Risk Governor emitiu a decisão correspondente.
A chave de assinatura vem APENAS do ambiente (vault em produção).
"""
import base64
import hashlib
import hmac
import json
import time

MODES = ("PAPER", "DEMO", "LIVE")
DEFAULT_TTL_SECONDS = 60  # autorizações vivem pouco: janela curta de execução
SYSTEM_VERSION = "alfaplatform-1.0"


class AuthorizationError(Exception):
    """Autorização ausente, inválida, expirada ou divergente. Fail-closed."""


class ExecutionAuthorization:
    """Emissão e verificação de tokens de autorização de execução."""

    REQUIRED = ("correlation_id", "signal_id", "risk_decision_id",
                "symbol", "side", "qty", "mode", "issued_at_ms",
                "expires_at_ms", "system_version", "decision_hash")

    # ------------------------------------------------------------------ emitir
    @staticmethod
    def issue(*, signing_key, correlation_id, signal_id, risk_decision_id,
              symbol, side, qty, mode, decision_payload=None,
              price_limit=None, ttl_seconds=DEFAULT_TTL_SECONDS,
              now_ms=None, system_version=SYSTEM_VERSION):
        """Emite token assinado. `decision_payload` (dict do Risk Governor)
        é o que vira `decision_hash` — a autorização prova a decisão que a
        gerou, não apenas a intenção."""
        if mode not in MODES:
            raise AuthorizationError(f"modo inválido: {mode!r} (use {MODES})")
        if not signing_key:
            raise AuthorizationError("chave de assinatura ausente (vault)")
        now = int(now_ms if now_ms is not None else time.time() * 1000)
        decision_hash = hashlib.sha256(json.dumps(
            decision_payload or {}, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()
        payload = {
            "correlation_id": correlation_id,
            "signal_id": signal_id,
            "risk_decision_id": risk_decision_id,
            "symbol": symbol, "side": str(side).upper(), "qty": float(qty),
            "price_limit": (float(price_limit) if price_limit is not None
                            else None),
            "mode": mode,
            "issued_at_ms": now,
            "expires_at_ms": now + int(ttl_seconds) * 1000,
            "system_version": system_version,
            "decision_hash": decision_hash,
        }
        return ExecutionAuthorization._seal(payload, signing_key)

    # -------------------------------------------------------------- verificar
    @staticmethod
    def verify(token, *, signing_key, now_ms=None, expected_mode=None,
               order=None):
        """Valida token e (opcional) vínculo com a ordem a executar.

        Levanta AuthorizationError com o código do motivo; nunca retorna
        parcial. `order` (dict como o do gateway) liga o token ao ato:
        símbolo, lado, quantidade e limite de preço devem casar.
        """
        if not token or not isinstance(token, str) or "." not in token:
            raise AuthorizationError("EXECUTION_AUTH_REQUIRED")
        body_b64, sig = token.rsplit(".", 1)
        try:
            raw = base64.urlsafe_b64decode(body_b64.encode())
            payload = json.loads(raw)
        except (ValueError, json.JSONDecodeError) as exc:
            raise AuthorizationError("AUTH_TAMPERED") from exc
        expected_sig = hmac.new((signing_key or "").encode(),
                                body_b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            raise AuthorizationError("AUTH_TAMPERED")
        missing = [k for k in ExecutionAuthorization.REQUIRED
                   if k not in payload]
        if missing:
            raise AuthorizationError(f"AUTH_INCOMPLETE: {missing}")
        now = int(now_ms if now_ms is not None else time.time() * 1000)
        if now > payload["expires_at_ms"]:
            raise AuthorizationError("AUTH_EXPIRED")
        if expected_mode and payload["mode"] != expected_mode:
            raise AuthorizationError(
                f"AUTH_MODE_MISMATCH: token={payload['mode']} "
                f"esperado={expected_mode}")
        if order is not None:
            if (payload["symbol"] != order.get("symbol")
                    or payload["side"] != str(order.get("side")).upper()
                    or abs(payload["qty"] - float(order.get("qty"))) > 1e-12):
                raise AuthorizationError("AUTH_ORDER_MISMATCH")
            price = order.get("price")
            if (payload.get("price_limit") is not None and price is not None
                    and float(price) > payload["price_limit"]):
                raise AuthorizationError("AUTH_PRICE_LIMIT_EXCEEDED")
        return payload

    # --------------------------------------------------------------- interno
    @staticmethod
    def _seal(payload, signing_key):
        body = json.dumps(payload, sort_keys=True,
                          separators=(",", ":")).encode()
        body_b64 = base64.urlsafe_b64encode(body).decode()
        sig = hmac.new(signing_key.encode(), body_b64.encode(),
                       hashlib.sha256).hexdigest()
        return body_b64 + "." + sig
