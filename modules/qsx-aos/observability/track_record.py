"""Gate 1 — track record de paper a partir do EventStore.

Métricas honestas: só reporta o que os dados sustentam. Fills de compra
sem venda de saída não geram retorno realizado; o relatório marca
explicitamente o que ainda está pendente em vez de inventar números.
"""
from datetime import datetime


def _ts_days(first, last):
    try:
        a = datetime.fromisoformat(first.replace("Z", "+00:00"))
        b = datetime.fromisoformat(last.replace("Z", "+00:00"))
        return round((b - a).total_seconds() / 86400, 2)
    except (TypeError, ValueError, AttributeError):
        return None


class TrackRecord:
    def __init__(self, store, marks=None):
        self.store = store
        self.marks = marks or {}
        self.fills = [e for e in store.by_type("PAPER_FILL")
                      if (e["payload"] or {}).get("qty")]
        self.vetoes = [e for e in store.by_type("PAPER_RISK_VETO")]
        self.runs = [e for e in store.by_type("PAPER_CYCLE")
                     ] or [e for e in store.by_type("PAPER_ORDER")]

    # ------------------------------------------------------------- métricas
    def report(self):
        by_inst = {}
        total_fees = 0.0
        for e in self.fills:
            p = e["payload"]
            inst = p["instrument"]
            d = by_inst.setdefault(inst, {"qty": 0.0, "cost": 0.0,
                                          "fills": 0, "buys": 0, "sells": 0})
            qty = float(p["qty"])
            price = float(p["price"])
            side = p.get("side", "buy")
            d["fills"] += 1
            d["qty"] += qty if side == "buy" else -qty
            d["cost"] += qty * price if side == "buy" else -qty * price
            total_fees += float(p.get("fees", 0.0))
            d["buys" if side == "buy" else "sells"] += 1

        realized = 0.0
        unrealized = 0.0
        positions = {}
        for inst, d in by_inst.items():
            positions[inst] = {"qty": round(d["qty"], 10),
                               "vwap_cost": round(d["cost"] / d["qty"], 6)
                               if d["qty"] else None,
                               "fills": d["fills"], "buys": d["buys"],
                               "sells": d["sells"]}
            if inst in self.marks and d["qty"] > 0:
                unrealized += d["qty"] * float(self.marks[inst]) - d["cost"]

        first = self.fills[0]["ts"] if self.fills else None
        last = self.fills[-1]["ts"] if self.fills else None
        n = len(self.fills)
        has_round_trip = any(d["sells"] > 0 for d in by_inst.values())
        ok, broken = self.store.verify_chain()

        return {
            "period": {"first_fill": first, "last_fill": last,
                       "days_elapsed": _ts_days(first, last),
                       "gate1_target_days": 90},
            "chain": {"integrity_ok": ok, "broken_seq": broken},
            "activity": {"fills": n, "risk_vetoes": len(self.vetoes),
                         "orders": len(self.runs)},
            "positions": positions,
            "economics": {"total_fees": round(total_fees, 10),
                          "unrealized_pnl": round(unrealized, 10) if self.marks else None,
                          "realized_pnl": round(realized, 10)},
            "pending_metrics": [],
            "notes": "PAPER_ONLY",
        }

    def with_pending(self, r=None):
        r = r or self.report()
        if not r["period"]["days_elapsed"] or r["period"]["days_elapsed"] < 90:
            r["pending_metrics"].append(
                "track record incompleto: decorridos "
                f"{r['period']['days_elapsed']} de 90 dias exigidos")
        if not any(p.get("sells") for p in r["positions"].values()):
            r["pending_metrics"].append(
                "sem round-trips (vendas): retorno realizado, drawdown, "
                "Sharpe e win-rate ficam PENDENTES até existirem saídas")
        if not self.marks:
            r["pending_metrics"].append(
                "sem marks de preço: PnL não realizado indisponível")
        r["gate1_passed"] = len(r["pending_metrics"]) == 0
        return r

    def to_json(self):
        import json
        return json.dumps(self.with_pending(), indent=2, default=str)


def build_report(store_path, marks=None, out_path=None):
    """CLI: python3 -m observability.track_record <store.db> [out.json]"""
    import json as _json
    import sys

    from core.event_store.event_store import EventStore
    store = EventStore(sys.argv[1])
    marks = _json.loads(sys.argv[2]) if len(sys.argv) > 2 else None
    report = TrackRecord(store, marks=marks).with_pending()
    text = _json.dumps(report, indent=2, default=str)
    if len(sys.argv) > 3:
        with open(sys.argv[3], "w", encoding="utf-8") as fh:
            fh.write(text)
    print(text)
    return 0 if report["gate1_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(build_report(None))
