"""Gate 3 — hard limits de risco para execução live.

Determinístico e fail-closed: dado ausente = veto. Aplicado no CORE,
antes do conector; a interface jamais valida ou amplia limites.
"""
from dataclasses import dataclass, field


class RiskLimitVeto(Exception):
    """Ordem recusada por limite de risco. Não é erro de sistema: é veto."""


@dataclass
class LiveRiskLimits:
    max_order_notional: float = 100.0        # USD por ordem (capital baixo)
    max_global_notional: float = 500.0       # exposição total simultânea
    max_position_notional: float = 300.0     # por instrumento
    daily_loss_limit_pct: float = 2.0        # stop diário: perde 2% do equity, para
    max_orders_per_minute: int = 6          # proteção contra loop/estouro
    _order_times: list = field(default_factory=list, repr=False)

    def check(self, order, position_notional, global_notional, equity,
              day_pnl, now_ms):
        """Valida uma ordem. Levanta RiskLimitVeto (fail-closed) ou retorna True."""
        for name, value in (("order", order), ("position", position_notional),
                            ("global", global_notional), ("equity", equity),
                            ("day_pnl", day_pnl), ("now_ms", now_ms)):
            if value is None:
                raise RiskLimitVeto(f"dados ausentes ({name}): fail-closed")

        qty = float(order.get("qty", 0))
        price = float(order.get("price") or 0)
        notional = qty * price if order.get("type") != "MARKET" else float(
            order.get("notional_estimate", qty * price))

        if notional > self.max_order_notional:
            raise RiskLimitVeto(
                f"notional da ordem {notional:.2f} > limite {self.max_order_notional:.2f}")
        if position_notional + notional > self.max_position_notional:
            raise RiskLimitVeto("limite de posição por instrumento excedido")
        if global_notional + notional > self.max_global_notional:
            raise RiskLimitVeto("limite de exposição global excedido")
        if equity <= 0:
            raise RiskLimitVeto("equity não-positivo: fail-closed")
        if day_pnl <= -equity * self.daily_loss_limit_pct / 100.0:
            raise RiskLimitVeto(
                f"stop diário atingido: day_pnl {day_pnl:.2f} <= "
                f"{-equity * self.daily_loss_limit_pct / 100.0:.2f}")

        self._order_times = [t for t in self._order_times
                             if now_ms - t <= 60_000]
        if len(self._order_times) >= self.max_orders_per_minute:
            raise RiskLimitVeto("rate de ordens por minuto excedida")
        self._order_times.append(now_ms)
        return True
