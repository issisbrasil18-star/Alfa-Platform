from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from uuid import uuid4
import hashlib, json

@dataclass(frozen=True)
class MarketHealthEvent:
    event_id: str
    event_type: str
    source_timestamp: str
    received_timestamp: str
    symbol: str
    status: str
    latency_ms: float
    depth: float = 0.0
    bid_ask_imbalance: float = 0.0
    spread: float = 0.0
    bids: int = 0
    asks: int = 0
    anomaly_codes: tuple[str, ...] = ()

    @classmethod
    def create(cls, *, symbol, source_timestamp, received_timestamp, status, latency_ms,
               depth=0.0, bid_ask_imbalance=0.0, spread=0.0, bids=0, asks=0,
               anomaly_codes=(), event_id=None):
        return cls(event_id or str(uuid4()), "MARKET_HEALTH_CHECK", source_timestamp,
                   received_timestamp, symbol.upper(), status, float(latency_ms),
                   float(depth), float(bid_ask_imbalance), float(spread), int(bids), int(asks), tuple(anomaly_codes))

    def to_dict(self): return asdict(self) | {"anomaly_codes": list(self.anomaly_codes)}
    def idempotency_key(self):
        body = {k:v for k,v in self.to_dict().items() if k != "event_id"}
        return "market-health:" + hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",",":"), allow_nan=False).encode()).hexdigest()
