from __future__ import annotations
from datetime import datetime, timezone
from .market_events import MarketHealthEvent

def _parse(ts):
    if isinstance(ts, datetime): dt=ts
    else: dt=datetime.fromisoformat(str(ts).replace('Z','+00:00'))
    if dt.tzinfo is None: raise ValueError('timestamp must be timezone-aware')
    return dt.astimezone(timezone.utc)

class TickMonitor:
    def __init__(self, critical_ms=500.0, degraded_ms=100.0, future_tolerance_ms=0.0):
        self.critical_ms=critical_ms; self.degraded_ms=degraded_ms; self.future_tolerance_ms=future_tolerance_ms
    def evaluate(self, symbol, source_timestamp, received_timestamp):
        try:
            src=_parse(source_timestamp); rec=_parse(received_timestamp)
        except Exception as e:
            return MarketHealthEvent.create(symbol=symbol, source_timestamp=str(source_timestamp), received_timestamp=str(received_timestamp), status='INVALID', latency_ms=float('nan') if False else 0.0, anomaly_codes=('INVALID_TIMESTAMP',))
        latency=(rec-src).total_seconds()*1000
        if latency < -self.future_tolerance_ms: status='INVALID'; codes=('FUTURE_TIMESTAMP',)
        elif latency >= self.critical_ms: status='CRITICAL'; codes=('LATENCY_CRITICAL',)
        elif latency >= self.degraded_ms: status='DEGRADED'; codes=('LATENCY_DEGRADED',)
        else: status='OK'; codes=()
        return MarketHealthEvent.create(symbol=symbol, source_timestamp=src.isoformat(), received_timestamp=rec.isoformat(), status=status, latency_ms=max(latency,0.0), anomaly_codes=codes)
