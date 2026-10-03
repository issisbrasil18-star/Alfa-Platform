"""QSX-AOS — RiskGovernor: gate de autorização obrigatório e determinístico.

Regra RC 1.0: nenhum sinal entra no path de execução paper sem passar
pelo RiskGovernor. Veto é final e auditado por evento.
"""


class RiskGovernor:
    def __init__(self, max_order_notional=100_000.0, max_position_qty=10.0):
        self.max_order_notional = max_order_notional
        self.max_position_qty = max_position_qty

    def authorize(self, order, position_qty, price):
        """Retorna (aprovada, veredito, motivo). Determinístico."""
        notional = float(order["qty"]) * float(price)
        if float(order["qty"]) <= 0:
            return False, "veto", "qty inválida"
        if (order["side"] == "sell"
                and 0 < float(order["qty"]) <= float(position_qty)):
            # saída REDUZ exposição: isenta do teto por ordem — vetar um
            # stop-loss por notional seria perigoso e não reduz risco
            return True, "approve", "saída reduz exposição"
        if notional > self.max_order_notional:
            return False, "veto", f"notional {notional:.2f} acima do limite {self.max_order_notional}"
        projected = position_qty + (float(order["qty"]) if order["side"] == "buy" else -float(order["qty"]))
        if abs(projected) > self.max_position_qty:
            return False, "veto", f"posição projetada {projected} excede limite {self.max_position_qty}"
        return True, "approve", "dentro dos limites"
