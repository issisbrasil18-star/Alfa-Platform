"""Cliente HTTP do backend /v1. Somente leitura e disparo de ciclo paper.
Nunca fala com exchanges."""
import os

import requests

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000")
TIMEOUT = 10


class BackendUnavailable(Exception):
    pass


def _call(method, path, **kw):
    url = f"{BACKEND_URL}{path}"
    try:
        resp = requests.request(method, url, timeout=TIMEOUT, **kw)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise BackendUnavailable(f"{url}: {exc}") from exc


def get_health():
    return _call("GET", "/v1/health")


def post_paper_run(symbol="BTCUSDT", interval="5m", equity=10000.0):
    return _call("POST", "/v1/paper/run",
                 json={"symbol": symbol, "interval": interval,
                       "equity": equity})


def get_state():
    return _call("GET", "/v1/state")


def get_events(limit=50):
    return _call("GET", f"/v1/events?limit={limit}")


def get_audit():
    return _call("GET", "/v1/audit/verify")
