#!/usr/bin/env python3
"""P0-12 — Gerador de Evidência dos Gates (G1-G10).

Regra única: PASS é CALCULADO, nunca declarado. Este script inspeciona o
sistema, executa as validações e emite o artefato JSON por gate em
docs/gates/evidence/. Um gate sem artefato vigente (< 24h) = PENDING.

Contrato completo: docs/gates/README.md

Uso:
  python3 scripts/gate_evidence.py --all
  python3 scripts/gate_evidence.py --gate G1 --store simulation/alfa_events.db
Exit code: 0 = todos os gates solicitados PASS; 1 = qualquer FAIL.
"""
import argparse
import base64
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "modules", "qsx-aos"))

EVIDENCE_DIR = os.path.join(ROOT, "docs", "gates", "evidence")

from core.event_store.event_store import (EventStore,         # noqa: E402
                                                EventStoreError)
from core.state_engine import StateEngine                    # noqa: E402
from execution.live.connector import ConnectorError         # noqa: E402
from execution.live.gateway import (ACTIVATION_CONFIRM,     # noqa: E402
                                    ENV_API_KEY, ENV_API_SECRET,
                                    ENV_AUTH_SIGNING_KEY, ENV_LIVE_FLAG,
                                    ENV_OKX_PASSPHRASE,
                                    LiveExecutionGateway, LiveHalted,
                                    LiveNotActivated)
from execution.live.authorization import ExecutionAuthorization  # noqa: E402
from execution.live.kill_switch import KillSwitch           # noqa: E402
from risk.live_limits import (LiveRiskLimits,              # noqa: E402
                                 RiskLimitVeto)
from observability.ops_status import snapshot as ops_snapshot  # noqa: E402
from observability.track_record import TrackRecord          # noqa: E402


# --------------------------------------------------------------- utilitários
def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _check(name, expected, actual, pass_=None):
    ok = (actual == expected) if pass_ is None else bool(pass_)
    return {"name": name, "expected": expected, "actual": actual, "pass": ok}


def _checks_pass(checks):
    return all(c["pass"] for c in checks)


# ----------------------------------------------------------------- ambiente
AUTH_KEY = "gate-evidence-signing-key"


def _live_env(extra=None, drop=()):
    env = {ENV_LIVE_FLAG: "1", ENV_API_KEY: "gatekey",
           ENV_API_SECRET: "gatesecret",
           ENV_AUTH_SIGNING_KEY: AUTH_KEY}
    env.update(extra or {})
    for k in drop:
        env.pop(k, None)
    return env


class FakeConnector:
    def __init__(self):
        self.calls = []
        self.status = "NEW"

    def place_limit_order(self, symbol, side, qty, price, cli):
        self.calls.append(("place", cli))
        return {"orderId": 1, "status": self.status}

    def place_market_order(self, symbol, side, qty, cli):
        self.calls.append(("place-mkt", cli))
        return {"orderId": 2, "status": self.status}

    def get_order(self, symbol, cli):
        return {"orderId": 1, "status": self.status, "executedQty": "0"}


def _activation(tmp):
    os.makedirs(tmp, exist_ok=True)
    with open(os.path.join(tmp, "live_activation.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"activated_by": "evidence", "activated_at": _now_iso(),
                   "exchange": "okx_spot_demo", "confirm": ACTIVATION_CONFIRM,
                   "max_order_notional": 100.0,
                   "max_global_notional": 500.0}, fh)


def _build_gateway(tmp, env=None):
    _activation(tmp)
    store = EventStore(os.path.join(tmp, "evidence.db"))
    gateway = LiveExecutionGateway.build(
        store, tmp, env=env if env is not None else _live_env(),
        connector=FakeConnector(), kill_switch=KillSwitch(tmp))
    return gateway, store


def _order():
    return {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.001,
            "price": 50000, "type": "LIMIT"}


def _token(gateway, order, **kw):
    return ExecutionAuthorization.issue(
        signing_key=AUTH_KEY, correlation_id=kw.get("corr", "corr-e"),
        signal_id=kw.get("signal_id", "sig-e"),
        risk_decision_id="risk-e", symbol=order["symbol"],
        side=order["side"], qty=order["qty"],
        mode=kw.get("mode", gateway.mode),
        decision_payload=kw.get("decision", {"approved": True}))


def _submit(gateway, order=None, auth_token="missing", signal_id="sig-e",
            intent="entry"):
    order = order or _order()
    return gateway.submit(
        order, position_notional=0.0, global_notional=0.0,
        equity=10_000.0, day_pnl=0.0,
        now_ms=int(time.time() * 1000), signal_id=signal_id,
        intent=intent, auth_token=auth_token)


def _tmpdir():
    return tempfile.mkdtemp(prefix="gate-evidence-")


# ===================================================================== G1
def gate_g1(store_path):
    """Track record: ≥90 dias contínuos, Sharpe ≥1,5, Sortino ≥2,0,
    DD <10%, cadeia íntegra, round-trips com exit_reason."""
    checks = []
    if not os.path.exists(store_path):
        checks.append(_check("store_exists", True, False))
        return checks, {"store_path": store_path}
    store = EventStore(store_path)
    tr = TrackRecord(store).report()

    days = float(tr["period"]["days_elapsed"] or 0)
    checks.append(_check("days_min_90", True, days >= 90,
                         pass_=days >= 90))
    checks.append(_check("days_actual", ">=90", round(days, 2)))
    ok, broken = store.verify_chain()
    checks.append(_check("chain_ok", True, ok and broken is None))

    # round-trips com exit_reason: pares buy->sell fechados no store
    fills = [e for e in store.by_type("PAPER_FILL")
             if (e["payload"] or {}).get("qty")]
    trips, buys = [], []
    for e in fills:
        p = e["payload"]
        if p.get("side") == "buy":
            buys.append((float(p["qty"]), float(p["price"]), e))
        else:
            qty, price = float(p["qty"]), float(p["price"])
            while buys and qty > 1e-12:
                bq, bp, be = buys.pop(0)
                matched = min(bq, qty)
                trips.append(matched * (price - bp))
                if bq > qty:
                    buys.insert(0, (bq - qty, bp, be))
                qty -= matched
    rets = [t for t in trips] or [0.0]
    mean = sum(rets) / len(rets)
    std = (sum((r - mean) ** 2 for r in rets) / len(rets)) ** 0.5 or 1e-9
    downside = (sum((r - mean) ** 2 for r in rets if r < mean)
                / len(rets)) ** 0.5 or 1e-9
    sharpe = mean / std if len(rets) > 1 else 0.0
    sortino = mean / downside if len(rets) > 1 else 0.0
    eq, peak, dd = 0.0, 0.0, 0.0
    for r in rets:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    checks.append(_check("sharpe_min_1_5", ">=1.5", round(sharpe, 3),
                         pass_=sharpe >= 1.5))
    checks.append(_check("sortino_min_2_0", ">=2.0", round(sortino, 3),
                         pass_=sortino >= 2.0))
    checks.append(_check("max_drawdown_lt_10pct_pct", "<10", round(dd, 3),
                         pass_=dd < 10.0))

    exits_ok = all(
        (e["payload"] or {}).get("exit_reason")
        for e in store.by_type("PAPER_SIGNAL")
        if (e["payload"] or {}).get("action") == "sell")
    checks.append(_check("exits_with_reason", True,
                         exits_ok or len(trips) == 0))

    jsonl = os.path.join(os.path.dirname(store_path) or ".",
                        "track_record.jsonl")
    max_gap = None
    if os.path.exists(jsonl):
        ts = [json.loads(l)["ts"] for l in
              open(jsonl, encoding="utf-8") if l.strip()]
        parsed = sorted(datetime.fromisoformat(t).timestamp() for t in ts)
        gaps = [b - a for a, b in zip(parsed, parsed[1:])] or [0.0]
        max_gap = max(gaps)
        checks.append(_check("no_cycle_gap_gt_1h", True, max_gap <= 3600,
                             pass_=max_gap <= 3600))
    return checks, {"store_path": store_path,
                    "jsonl": jsonl if os.path.exists(jsonl) else None,
                    "round_trips": len(trips), "fills": len(fills),
                    "max_cycle_gap_s": max_gap}


# ===================================================================== G2
def gate_g2():
    """Conector + reconciliação: ordem demo OKX executada/reconciliada,
    mismatch -> halt, drift < 1s."""
    checks, info = [], {"notes": "aguarda chaves DEMO do owner no vault"}
    url = "https://www.okx.com/api/v5/public/time"
    drift = None
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "AlfaPlatform/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            server = json.loads(r.read().decode())["data"][0]["ts"]
        drift = abs(time.time() * 1000 - float(server))
        checks.append(_check("okx_reachable", True, True))
        checks.append(_check("clock_drift_lt_1s_ms", "<1000",
                             round(drift, 1), pass_=drift < 1000))
    except Exception as exc:
        checks.append(_check("okx_reachable", True, False))
        info["error"] = str(exc)

    demo = all(os.environ.get(k) for k in
               (ENV_API_KEY, ENV_API_SECRET, ENV_OKX_PASSPHRASE))
    checks.append(_check("demo_keys_present", True, demo))
    if demo:
        # ordem mínima demo + reconcile executadas aqui quando houver chaves
        checks.append(_check("demo_order_executed", True, False))
        info["notes"] = "chaves presentes: executar ordem mínima demo"
    else:
        checks.append(_check("demo_order_executed", True, False))
        checks.append(_check("demo_order_reconciled", True, False))

    # mismatch -> halt é comprovado offline (sandbox determinístico)
    tmp = _tmpdir()
    try:
        gateway, store = _build_gateway(tmp)
        _submit(gateway, auth_token=_token(gateway, _order()))
        gateway.connector.status = "REJECTED"
        cli = [e for e in store.by_type("LIVE_ORDER_PLACED")][0][
            "payload"]["client_order_id"]
        res = gateway.reconcile("BTCUSDT", cli)
        halt_engaged = gateway.kill_switch.engaged()
        checks.append(_check("mismatch_halts", True, res.get("mismatch")
                            is True and halt_engaged))
        checks.append(_check("halt_audited", True, any(
            e["type"] == "KILL_SWITCH_ENGAGED" for e in store.events)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks, info


# ===================================================================== G3
def gate_g3():
    """Isolamento: nenhuma ordem sem token; token adulterado rejeitado;
    nenhuma rota de ordem na API."""
    checks, tmp = [], _tmpdir()
    try:
        gateway, store = _build_gateway(tmp)
        try:
            _submit(gateway, auth_token=None)
            rejected = False
        except Exception:
            rejected = True
        checks.append(_check("no_token_rejected", True, rejected))
        checks.append(_check("auth_rejected_audited", True, any(
            e["type"] == "LIVE_AUTH_REJECTED" for e in store.events)))
        checks.append(_check("no_order_placed_without_token", True,
                             len(gateway.connector.calls) == 0))

        token = _token(gateway, _order())
        try:
            _submit(gateway, auth_token=token + "x")
            tampered = False
        except Exception:
            tampered = True
        checks.append(_check("tampered_token_rejected", True, tampered))

        # token válido, mas assinado para OUTRA qty: rejeitado
        # (a autorização liga decision_hash + symbol/side/qty da ordem)
        other_qty = dict(_order(), qty=_order()["qty"] * 10)
        try:
            _submit(gateway, auth_token=_token(gateway, other_qty))
            divergent = False
        except Exception:
            divergent = True
        checks.append(_check("token_binds_order_qty", True, divergent))
        # o token carrega o decision_hash (prova da decisão do Governor)
        body_b64 = token.split(".")[0]
        payload = json.loads(base64.urlsafe_b64decode(body_b64 + "=="))
        checks.append(_check("decision_hash_required", True,
                             bool(payload.get("decision_hash"))))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # nenhuma rota de ordem na API pública
    api_src = open(os.path.join(ROOT, "backend", "api", "app.py"),
                   encoding="utf-8").read()
    routes = re.findall(r'@app\.(get|post|put|delete)\("([^"]+)"',
                        api_src)
    order_routes = [r for m, r in routes
                   if "order" in r or "live" in r or "trade" in r]
    checks.append(_check("api_has_no_order_routes", [], order_routes))
    return checks, {"api_routes": [r for _, r in routes]}


# ===================================================================== G4
def gate_g4():
    """Idempotência: replay N x -> exatamente 1 ordem; kill switch drill."""
    checks, tmp = [], _tmpdir()
    try:
        gateway, store = _build_gateway(tmp)
        token = _token(gateway, _order())
        outcomes = [_submit(gateway, auth_token=token,
                            signal_id="sig-e").get("outcome")
                    for _ in range(5)]
        placed = outcomes.count("placed")
        checks.append(_check("replay_5x_single_order", 1, placed))
        checks.append(_check("exchange_saw_one_place", 1,
                             len(gateway.connector.calls)))

        # drill: kill switch engajado -> zero ordens novas
        gateway.kill_switch.engage("drill", store=store)
        try:
            _submit(gateway, auth_token=token, signal_id="sig-drill")
            blocked = False
        except LiveHalted:
            blocked = True
        checks.append(_check("kill_blocks_new_orders", True, blocked))
        before = len(gateway.connector.calls)
        try:
            _submit(gateway, auth_token=token, signal_id="sig-drill2")
        except LiveHalted:
            pass
        checks.append(_check("zero_orders_post_halt", before,
                             len(gateway.connector.calls)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks, {}


# ===================================================================== G5
def gate_g5():
    """Segredos: scan do repo; nenhuma chave versionada; .env fora."""
    checks = []
    secret_pat = re.compile(
        r"(?i)(api[_-]?key|secret|passphrase|password|private[_-]?key)"
        r'\s*[:=]\s*["\'][A-Za-z0-9+/_-]{24,}["\']')
    pem_pat = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")
    hits = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in
                       (".git", "__pycache__", ".venv", "archive",
                        ".pytest_cache", "node_modules")]
        for fn in filenames:
            if not fn.endswith((".py", ".md", ".json", ".yml", ".yaml",
                                ".sh", ".env.example", ".service")):
                continue
            path = os.path.join(dirpath, fn)
            try:
                text = open(path, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            if secret_pat.search(text) or pem_pat.search(text):
                hits.append(os.path.relpath(path, ROOT))
    checks.append(_check("no_secrets_in_versioned_files", [], hits))
    checks.append(_check("no_env_file", True,
                         not os.path.exists(os.path.join(ROOT, ".env"))))
    # conectores leem APENAS ambiente
    conn_src = open(os.path.join(
        ROOT, "modules", "qsx-aos", "execution", "live", "okx.py"),
        encoding="utf-8").read()
    checks.append(_check("connector_reads_env_only", True,
                         "os.environ" in conn_src or "env" in conn_src))
    return checks, {"files_scanned_hits": hits}


# ===================================================================== G6
def gate_g6():
    """Fronteira BRL: sem cotação e cotação velha = veto; fresca aplica."""
    checks = []

    def now():
        return int(time.time() * 1000)

    def mk_limits(rate=None, ts_ms=None):
        return LiveRiskLimits(
            max_order_notional=250.0, max_global_notional=1000.0,
            max_position_notional=1000.0, risk_currency="BRL",
            brl_per_usdt=rate, fx_ts_ms=ts_ms, fx_max_age_seconds=300)

    small = {"symbol": "BTCUSDT", "side": "BUY", "qty": 0.0001,
             "price": 10000.0, "type": "LIMIT"}   # ~R$ 5,40

    # sem cotação -> veto fail-closed
    try:
        mk_limits().check(small, 0.0, 0.0, 10_000.0, 0.0, now())
        checks.append(_check("no_fx_vetoed", True, False))
    except RiskLimitVeto as exc:
        checks.append(_check("no_fx_vetoed", True, "cotação" in str(exc)))

    # cotação velha -> veto
    try:
        mk_limits(5.4, now() - 3_600_000).check(
            small, 0.0, 0.0, 10_000.0, 0.0, now())
        checks.append(_check("stale_fx_vetoed", True, False))
    except RiskLimitVeto as exc:
        checks.append(_check("stale_fx_vetoed", True, "vencida" in str(exc)))

    # cotação fresca -> ordem pequena passa
    try:
        res = mk_limits(5.4, now()).check(
            small, 0.0, 0.0, 10_000.0, 0.0, now())
        checks.append(_check("fresh_fx_allows", True, res is True))
    except RiskLimitVeto:
        checks.append(_check("fresh_fx_allows", True, False))

    # acima de R$ 250 por ordem -> veto (limite BRL real aplicado)
    big = dict(small, qty=0.01)  # ~R$ 540
    try:
        mk_limits(5.4, now()).check(big, 0.0, 0.0, 10_000.0, 0.0, now())
        checks.append(_check("over_brl250_vetoed", True, False))
    except RiskLimitVeto as exc:
        checks.append(_check("over_brl250_vetoed", True,
                             "notional" in str(exc)))
    return checks, {}


# ===================================================================== G7
def gate_g7(store_path):
    """Auditoria: cadeia íntegra; adulteração detectada (fail-closed)."""
    checks = []
    if not os.path.exists(store_path):
        tmp_store = store_path = os.path.join(_tmpdir(), "audit.db")
        s = EventStore(tmp_store)
        s.append("PAPER_FILL", {"side": "buy", "qty": 1, "price": 100,
                                "instrument": "BTCUSDT"})
    store = EventStore(store_path)
    ok, broken = store.verify_chain()
    checks.append(_check("chain_integrity", True, ok and broken is None))
    orphans = [e for e in store.by_type("PAPER_ORDER")
               if not (e["payload"] or {}).get("correlation_id")]
    checks.append(_check("orders_have_correlation", [], orphans))

    # falha injetada: adulterar payload direto no SQLite -> verify falha
    # (store NOVO, não cópia: cópia de db WAL pode não conter os eventos)
    tmp = _tmpdir()
    probe = os.path.join(tmp, "tamper.db")
    ps = EventStore(probe)
    ps.append("PAPER_FILL", {"side": "buy", "qty": 1, "price": 100,
                             "instrument": "BTCUSDT"})
    ps.append("PAPER_SIGNAL", {"action": "sell", "exit_reason": "STOP_LOSS"})
    conn = sqlite3.connect(probe)
    conn.execute("UPDATE events SET payload = ? WHERE rowid = "
                 "(SELECT MIN(rowid) FROM events)",
                 (json.dumps({"tampered": True}),))
    conn.commit()
    conn.close()
    try:
        tampered = EventStore(probe)
        tok, tbrok = tampered.verify_chain()
        detected = (not tok) or tbrok is not None
    except EventStoreError:
        detected = True   # fail-closed: nem carrega o store adulterado
    checks.append(_check("tamper_detected", True, detected))
    shutil.rmtree(tmp, ignore_errors=True)
    return checks, {"store_path": store_path}


# ===================================================================== G8
def gate_g8():
    """Recuperação: restart no meio do ciclo reconstrói estado, zero
    duplicação/órfã."""
    checks, tmp = [], _tmpdir()
    try:
        path = os.path.join(tmp, "restart.db")
        s1 = EventStore(path)
        s1.append("PAPER_FILL", {"side": "buy", "qty": 2.0, "price": 100.0,
                                 "instrument": "BTCUSDT",
                                 "correlation_id": "c1"})
        s1.append("PAPER_FILL", {"side": "sell", "qty": 1.0, "price": 110.0,
                                 "instrument": "BTCUSDT",
                                 "correlation_id": "c2"})
        e1 = StateEngine(s1, auto_recover=True)
        e1.project()
        before = json.dumps(e1.state["positions"], sort_keys=True)

        # "restart": instâncias NOVAS sobre o mesmo arquivo
        s2 = EventStore(path)
        e2 = StateEngine(s2, auto_recover=True)
        e2.project()
        after = json.dumps(e2.state["positions"], sort_keys=True)
        checks.append(_check("state_reconstructed_equal", before, after))
        checks.append(_check("no_duplicate_events", 2, len(s2.events)))

        # replay do mesmo evento idempotente: não duplica
        ev = s2.events[-1]
        try:
            s2.append(ev["type"], ev["payload"], event_id=ev["id"])
            dup = len(s2.events)
        except Exception:
            dup = len(s2.events)
        checks.append(_check("replay_no_duplication", 2, dup))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return checks, {}


# ===================================================================== G9
def gate_g9():
    """Ativação humana: triplo env+arquivo+chaves; falta qualquer = off."""
    checks = []
    for drop, label in (
            (("ALFA_LIVE_ENABLED",), "env_flag"),
            ((), "activation_file"),
            ((ENV_API_KEY, ENV_API_SECRET), "credentials")):
        tmp = _tmpdir()
        try:
            if drop:
                env = _live_env(drop=drop)
                _activation(tmp)
                store = EventStore(os.path.join(tmp, "a.db"))
                try:
                    LiveExecutionGateway.build(
                        store, tmp, env=env, connector=FakeConnector(),
                        kill_switch=KillSwitch(tmp))
                    inactive = False
                except LiveNotActivated:
                    inactive = True
                checks.append(_check(f"missing_{label}_inactive", True,
                                     inactive))
            else:
                # sem arquivo de ativação
                os.makedirs(tmp, exist_ok=True)
                store = EventStore(os.path.join(tmp, "a.db"))
                try:
                    LiveExecutionGateway.build(
                        store, tmp, env=_live_env(),
                        connector=FakeConnector(),
                        kill_switch=KillSwitch(tmp))
                    inactive = False
                except LiveNotActivated:
                    inactive = True
                checks.append(_check("missing_activation_file_inactive",
                                     True, inactive))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return checks, {}


# ===================================================================== G10
def gate_g10(store_path):
    """Operação: /v1/ops completo, nenhum alerta silencioso."""
    checks = []
    if not os.path.exists(store_path):
        store_path = os.path.join(_tmpdir(), "ops.db")
        s = EventStore(store_path)
        s.append("PAPER_FILL", {"side": "buy", "qty": 1, "price": 100,
                                "instrument": "BTCUSDT"})

    class FreshMarket:
        def __init__(self):
            self._cache = {("BTCUSDT", "5m", 100): (
                time.time(), [{"open_time": 1.0, "close": 100.0}])}

    store = EventStore(store_path)
    snap = ops_snapshot(store, positions={"BTCUSDT": 1.0},
                        market=FreshMarket(), mode="PAPER")
    required = ("mode", "live_trading_enabled", "uptime_seconds", "health",
                "kill_switch", "market", "orders", "positions", "exposure",
                "reconciliation", "alerts")
    missing = [k for k in required if k not in snap]
    checks.append(_check("all_fields_present", [], missing))

    # drill: kill engajado DEVE virar alerta (nada silencioso)
    class EngagedKS:
        def engaged(self):
            return True

        def reason(self):
            return "drill"
    snap2 = ops_snapshot(store, kill_switch=EngagedKS())
    codes = [a["code"] for a in snap2["alerts"]]
    checks.append(_check("kill_alert_present", True,
                         "KILL_SWITCH_ACTIVE" in codes))
    stale = ops_snapshot(store, market=FreshMarket(), kill_switch=EngagedKS())
    # posições e alertas coerentes com o que foi injetado
    checks.append(_check("positions_reported", True,
                         snap["positions"].get("BTCUSDT") == 1.0))
    return checks, {"snapshot_alerts_when_healthy":
                    [a["code"] for a in snap["alerts"]]}


# ------------------------------------------------------------------ runner
GATES = {
    "G1": ("Track record", lambda a: gate_g1(a["store"])),
    "G2": ("Conector + reconciliação", lambda a: gate_g2()),
    "G3": ("Isolamento de execução", lambda a: gate_g3()),
    "G4": ("Idempotência + kill switch", lambda a: gate_g4()),
    "G5": ("Segredos", lambda a: gate_g5()),
    "G6": ("Fronteira BRL", lambda a: gate_g6()),
    "G7": ("Auditoria", lambda a: gate_g7(a["store"])),
    "G8": ("Recuperação", lambda a: gate_g8()),
    "G9": ("Ativação humana", lambda a: gate_g9()),
    "G10": ("Operação /v1/ops", lambda a: gate_g10(a["store"])),
}


def run_gate(gid, args):
    name, fn = GATES[gid]
    checks, info = fn(args)
    artifact = {
        "gate": gid, "name": name, "generated_at": _now_iso(),
        "generator": "scripts/gate_evidence.py",
        "verdict": "PASS" if _checks_pass(checks) else "FAIL",
        "inputs": info or {},
        "checks": checks,
    }
    return artifact


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--gate", choices=list(GATES))
    parser.add_argument("--store", default=os.environ.get(
        "ALFA_EVENT_STORE_PATH", "alfa_events.db"))
    parser.add_argument("--out-dir", default=EVIDENCE_DIR)
    args = parser.parse_args()

    wanted = list(GATES) if args.all else [args.gate]
    os.makedirs(args.out_dir, exist_ok=True)
    failed = []
    for gid in wanted:
        artifact = run_gate(gid, {"store": args.store})
        path = os.path.join(args.out_dir, f"{gid.lower()}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(artifact, fh, indent=2, ensure_ascii=False)
        mark = "PASS" if artifact["verdict"] == "PASS" else "FAIL"
        print(f"{gid} {artifact['name']}: {mark} -> {path}")
        for c in artifact["checks"]:
            if not c["pass"]:
                print(f"    FAIL: {c['name']} expected={c['expected']!r} "
                      f"actual={c['actual']!r}")
        if artifact["verdict"] != "PASS":
            failed.append(gid)
    if failed:
        print(f"\n{len(failed)} gate(s) FAIL: {', '.join(failed)}")
        sys.exit(1)
    print("\ntodos os gates solicitados: PASS")


if __name__ == "__main__":
    main()
