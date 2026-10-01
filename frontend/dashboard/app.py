"""Alfa-Platform Dashboard — interface do pipeline paper (PAPER_ONLY).

Substitui o frontend Tucatreder, cujo código-fonte nunca foi fornecido.
Read/trigger: lê estado, eventos e auditoria e dispara ciclos paper via
backend /v1. Nunca fala com exchanges; modo live não existe nesta release.
"""
import os

from flask import Flask, flash, redirect, render_template, request, url_for

import apiclient
from apiclient import BackendUnavailable

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or os.urandom(32).hex()


def _safe(fn, *args, **kw):
    try:
        return fn(*args, **kw), None
    except BackendUnavailable as exc:
        return None, str(exc)


@app.route("/", methods=["GET", "POST"])
def index():
    error = None
    if request.method == "POST":
        symbol = request.form.get("symbol", "BTCUSDT").strip() or "BTCUSDT"
        try:
            equity = float(request.form.get("equity", 10000))
        except ValueError:
            equity = 10000.0
        result, err = _safe(apiclient.post_paper_run, symbol=symbol, equity=equity)
        if err:
            error = err
        else:
            flash(f"Ciclo paper: {result['outcome']} ({result.get('correlation_id', '-')})")
        return redirect(url_for("index"))

    health, err = _safe(apiclient.get_health)
    state, err2 = _safe(apiclient.get_state)
    events, err3 = _safe(apiclient.get_events, 20)
    error = err or err2 or err3
    return render_template("index.html", health=health, state=state,
                           events=(events or {}).get("events", []),
                           error=error, backend_url=os.environ.get(
                               "BACKEND_URL", "http://127.0.0.1:8000"))


@app.route("/events")
def events_page():
    limit = request.args.get("limit", 100, type=int)
    events, err = _safe(apiclient.get_events, limit)
    return render_template("events.html", events=(events or {}).get("events", []),
                           total=(events or {}).get("total", 0), error=err)


@app.route("/audit")
def audit_page():
    audit, err = _safe(apiclient.get_audit)
    return render_template("audit.html", audit=audit, error=err)


if __name__ == "__main__":
    app.run(host=os.environ.get("DASHBOARD_HOST", "0.0.0.0"),
            port=int(os.environ.get("DASHBOARD_PORT", 5000)))
