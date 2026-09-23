"""QSX-AOS — RC 0.10/1.0: Microstructure Simulator (RESEARCH_ONLY).

Componentes recuperados e adaptados: livro L2, fila/resting orders,
partial fills, maker/taker, latência determinística (uma amostra por
ordem) e market impact. O livro é semeado deterministicamente a partir
da liquidez do candle — aproximação explícita, não L2 histórico.

Nenhum cliente de exchange, API key, rota live ou capital real é
alcançável por este módulo.
"""
import hashlib
import math
from dataclasses import dataclass, field

MAKER_FEE = 0.001
TAKER_FEE = 0.001
LEVELS = 10


@dataclass
class L2OrderBook:
    """Livro determinístico semeado da liquidez do candle (aproximação)."""
    bids: list = field(default_factory=list)  # [(price, qty)] decrescente
    asks: list = field(default_factory=list)  # [(price, qty)] crescente

    @classmethod
    def from_candle(cls, candle, levels=LEVELS):
        high, low = float(candle["high"]), float(candle["low"])
        close = float(candle["close"])
        volume = float(candle.get("volume", 0.0))
        spread = max(high - low, 1e-9)
        per_level = max(volume / levels, 1e-9)
        # seed determinística a partir do conteúdo do candle
        seed = int(hashlib.sha256(
            f"{high}|{low}|{close}|{volume}".encode()).hexdigest()[:8], 16)
        bids, asks = [], []
        for i in range(levels):
            # distribui níveis entre low e close (bids) e close e high (asks)
            bid_price = close - (close - low) * (i + 1) / levels
            ask_price = close + (high - close) * (i + 1) / levels
            jitter = ((seed >> (i % 16)) % 7 - 3) * 1e-9
            bids.append((max(bid_price + jitter, low), per_level))
            asks.append((min(ask_price + jitter, high), per_level))
        return cls(bids=bids, asks=asks)

    def depth(self, side):
        return sum(q for _, q in (self.bids if side == "sell" else self.asks))


@dataclass
class ExecutionResult:
    status: str            # filled | partial | rejected
    filled_qty: float
    avg_price: float
    fees: float
    latency_ms: float
    impact_bps: float
    maker: bool
    remaining_qty: float


class ExecutionSimulator:
    """Simulador paper: nunca chama exchange. Uma amostra determinística
    de latência por ordem (fix RC 1.0 de amostragem duplicada)."""

    def __init__(self, maker_fee=MAKER_FEE, taker_fee=TAKER_FEE):
        self.maker_fee = maker_fee
        self.taker_fee = taker_fee

    def _latency_ms(self, order, book):
        """Uma única amostra determinística por ordem."""
        seed = int(hashlib.sha256(
            f"{order['instrument']}|{order['side']}|{order['qty']}|"
            f"{order['type']}|{len(book.bids)}|{book.bids[0][0]}".encode()
        ).hexdigest()[:8], 16)
        return 50 + (seed % 450)  # 50–499ms

    def _impact_bps(self, qty, book_depth):
        if book_depth <= 0:
            return 0.0
        return round(10.0 * math.sqrt(min(qty / book_depth, 1.0)), 4)

    def execute(self, order, candle):
        book = L2OrderBook.from_candle(candle)
        side = order["side"]          # buy | sell
        qty = float(order["qty"])
        instrument = order["instrument"]
        latency = self._latency_ms(order, book)

        if qty <= 0:
            return ExecutionResult("rejected", 0.0, 0.0, 0.0, latency, 0.0, False, qty)

        maker = order.get("type") == "limit" and order.get("limit_price") is not None
        levels = book.asks if side == "buy" else book.bids
        fee_rate = self.maker_fee if maker else self.taker_fee

        if maker:
            # resting order: consome liquidez ao alcance do preço limite
            limit_price = float(order["limit_price"])
            reachable = [(p, q) for p, q in levels if p <= limit_price] if side == "buy" \
                else [(p, q) for p, q in levels if p >= limit_price]

        remaining, filled_cost, filled_qty = qty, 0.0, 0.0
        for price, available in levels:
            if maker and not any(abs(price - p) < 1e-12 for p, _ in (reachable or [])):
                continue
            take = min(remaining, available)
            if take <= 0:
                break
            filled_cost += take * price
            filled_qty += take
            remaining -= take
            if remaining <= 0:
                break

        if filled_qty <= 0:
            return ExecutionResult("rejected", 0.0, 0.0, 0.0, latency, 0.0, maker, qty)

        avg_price = filled_cost / filled_qty
        depth = book.depth(side)
        impact = self._impact_bps(filled_qty, depth)
        avg_price *= (1 + impact / 10000.0) if side == "buy" else (1 - impact / 10000.0)
        fees = filled_qty * avg_price * fee_rate
        status = "filled" if remaining <= 1e-12 else "partial"
        return ExecutionResult(status, round(filled_qty, 10), round(avg_price, 10),
                               round(fees, 10), latency, impact, maker,
                               round(max(remaining, 0.0), 10))
