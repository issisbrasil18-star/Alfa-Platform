"""Gate 4 — kill switch físico (arquivo + evento auditável).

Engajar o kill switch para TODA ordem live imediatamente. O gateway
verifica o switch ANTES de cada envio; arquivo presente = halted.
Falha de leitura = halted (fail-closed). Release exige confirmação
explícita e é registrado no EventStore.
"""
import json
import os
import time
from datetime import datetime, timezone

HALT_FILENAME = "live_halt.json"
RELEASE_CONFIRM = "I UNDERSTAND THE RISK"


class KillSwitch:
    def __init__(self, state_dir):
        self.state_dir = state_dir
        self.halt_path = os.path.join(state_dir, HALT_FILENAME)

    def _read(self):
        try:
            with open(self.halt_path, encoding="utf-8") as fh:
                return json.load(fh)
        except FileNotFoundError:
            return None
        except (OSError, json.JSONDecodeError):
            return {"engaged": True, "reason": "arquivo de halt ilegível",
                    "ts": None, "corrupt": True}

    def engaged(self):
        data = self._read()
        if data is None:
            return False
        return bool(data.get("engaged", True))  # falta do campo = halted

    def reason(self):
        data = self._read()
        return (data or {}).get("reason")

    def engage(self, reason, store=None, correlation_id=None):
        os.makedirs(self.state_dir, exist_ok=True)
        payload = {"engaged": True, "reason": str(reason),
                    "ts": datetime.now(timezone.utc).isoformat()}
        with open(self.halt_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        if store is not None:
            store.append("KILL_SWITCH_ENGAGED", {"reason": str(reason),
                                                 "idempotency_key":
                                                 f"kill-{int(time.time()*1000)}"},
                         correlation_id=correlation_id)
        return payload

    def release(self, confirm, store=None, correlation_id=None):
        if confirm != RELEASE_CONFIRM:
            raise ValueError(
                f"confirmação obrigatória: passe exatamente {RELEASE_CONFIRM!r}")
        os.remove(self.halt_path)
        if store is not None:
            store.append("KILL_SWITCH_RELEASED",
                        {"by": "operator", "idempotency_key":
                         f"ksrel-{int(time.time()*1000)}"},
                        correlation_id=correlation_id)
        return {"engaged": False}
