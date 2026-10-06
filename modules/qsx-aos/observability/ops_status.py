"""QSX-AOS — Observabilidade operacional (P0-07).

`snapshot()` monta a visão determinística da OPERAÇÃO (não é dashboard
bonito): modo, saúde, uptime, kill switch, mercado (fonte/frescura),
exposição, contadores de ordens, posições, reconciliação e ALERTAS.

Regra do P0-07 (PASS): nenhum alerta silencioso — todo evento crítico
(kill switch, cadeia quebrada, mercado velho, reconciliação divergente,
órfã) aparece na lista `alerts` do snapshot.

Entradas explícitas, zero chamadas de rede: quem chama injeta o store,
posições projetadas e o serviço de mercado (cache local). Fail-closed:
qualquer peça ausente vira alerta, nunca silêncio.
"""

from core.event_store.event_store import EventStore

MAX_STALE_SECONDS = 600.0   # 2 candles de 5m sem atualização = ALERTA


def market_info(market):
    """Fonte, último fetch e frescura do cache do serviço de mercado."""
    source = type(market).__name__ if market is not None else None
    if market is None:
        return {"source": None, "last_fetch_ts": None,
                "last_candle_open_ms": None, "stale": True,
                "cache_empty": True}
    cache = getattr(market, "_cache", None) or {}
    if not cache:
        return {"source": source, "last_fetch_ts": None,
                "last_candle_open_ms": None, "stale": True,
                "cache_empty": True}
    # entrada de cache mais recente: (ts, candles)
    last_fetch, candles = max(cache.values(), key=lambda v: v[0])
    last_candle_ms = (float(candles[-1].get("open_time"))
                      if candles else None)
    import time
    age = time.time() - float(last_fetch)
    return {
        "source": source,
        "last_fetch_ts": last_fetch,
        "last_candle_open_ms": last_candle_ms,
        "age_seconds": round(age, 1),
        "stale": bool(age > MAX_STALE_SECONDS),
        "cache_empty": False,
    }


def _order_counters(store):
    """Contadores determinísticos derivados do EventStore."""
    types = {}
    for e in store.events:
        types[e["type"]] = types.get(e["type"], 0) + 1
    return {
        "paper_fills": types.get("PAPER_FILL", 0),
        "live_orders_placed": types.get("LIVE_ORDER_PLACED", 0),
        "live_auth_rejected": types.get("LIVE_AUTH_REJECTED", 0),
        "live_risk_veto": types.get("LIVE_RISK_VETO", 0),
        "kill_switch_engaged": types.get("KILL_SWITCH_ENGAGED", 0),
        "reconciliations": types.get("LIVE_RECONCILIATION", 0),
        "orphan_orders_detected": types.get("LIVE_ORPHAN_ORDER_DETECTED", 0),
    }


def _last_reconciliation(store):
    for e in reversed(store.events):
        if e["type"] == "LIVE_RECONCILIATION":
            p = e["payload"] or {}
            return {"last_mismatch": bool(p.get("mismatch")),
                    "last_client_order_id": p.get("client_order_id"),
                    "last_remote_status": p.get("remote_status")}
    return {"last_mismatch": False, "last_client_order_id": None,
            "last_remote_status": None}


def snapshot(store: EventStore, positions=None, market=None,
             kill_switch=None, mode="PAPER", live_trading_enabled=False,
             process_started_ms=None, now_ms=None) -> dict:
    """Snapshot determinístico da operação. Toda peça crítica vira
    campo explícito; todo problema vira ALERTA — nunca silêncio."""
    import time
    now_ms = float(now_ms if now_ms is not None else time.time() * 1000)

    ok, broken = store.verify_chain()
    mk = market_info(market)
    counters = _order_counters(store)
    recon = _last_reconciliation(store)
    audit_alerts = [e for e in store.events if e["type"] == "AUDIT_ALERT"]
    last_audit = (audit_alerts[-1]["payload"] if audit_alerts else None)

    ks = {"engaged": False, "reason": None}
    if kill_switch is not None:
        ks = {"engaged": bool(kill_switch.engaged()),
              "reason": kill_switch.reason()}

    positions = dict(positions or {})
    uptime_s = (round((now_ms - float(process_started_ms)) / 1000.0, 1)
                if process_started_ms is not None else None)

    alerts = []
    if ok is False or broken is not None:
        alerts.append({"code": "EVENT_CHAIN_BROKEN",
                       "detail": f"broken_seq={broken}"})
    if ks["engaged"]:
        alerts.append({"code": "KILL_SWITCH_ACTIVE",
                       "detail": ks["reason"] or "engaged"})
    if mk.get("stale") or mk.get("cache_empty"):
        alerts.append({"code": "MARKET_STALE" if not mk.get("cache_empty")
                       else "MARKET_NO_DATA",
                       "detail": f"source={mk.get('source')} "
                                 f"age={mk.get('age_seconds')}s"})
    if recon["last_mismatch"]:
        alerts.append({"code": "RECONCILIATION_MISMATCH",
                       "detail": f"order={recon['last_client_order_id']} "
                                 f"remote={recon['last_remote_status']}"})
    if counters["orphan_orders_detected"] > 0:
        alerts.append({"code": "ORPHAN_ORDER_DETECTED",
                       "detail": f"count={counters['orphan_orders_detected']}"})
    if last_audit:
        codes = [f["code"] for f in (last_audit.get("findings") or [])]
        alerts.append({"code": "AUDIT_FAILURE",
                       "detail": f"findings={codes}"})
    if live_trading_enabled and not ks["engaged"] and mode == "LIVE":
        # operando LIVE sem kill switch armado é o estado normal —
        # mas o snapshot nunca esconde que está vivo
        alerts.append({"code": "LIVE_TRADING_ACTIVE",
                       "detail": "ordens reais podem ser enviadas"})

    return {
        "mode": mode,
        "live_trading_enabled": bool(live_trading_enabled),
        "uptime_seconds": uptime_s,
        "health": {
            "chain_ok": ok, "broken_seq": broken,
            "event_count": len(store.events),
        },
        "kill_switch": ks,
        "market": mk,
        "orders": counters,
        "positions": positions,
        "exposure": {
            "open_symbols": [s for s, q in positions.items()
                             if float(q or 0) > 1e-12],
            "total_open_qty": round(
                sum(float(q or 0) for q in positions.values()), 10),
        },
        "reconciliation": recon,
        "audit": {"last_alert": last_audit is not None,
                  "findings_count": len((last_audit or {}).get("findings")
                                        or [])},
        "alerts": alerts,
    }
