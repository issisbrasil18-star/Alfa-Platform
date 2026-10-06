from __future__ import annotations
from datetime import datetime, timezone
from .market_events import MarketHealthEvent

def _ts(ts):
    dt=ts if isinstance(ts,datetime) else datetime.fromisoformat(str(ts).replace('Z','+00:00'))
    if dt.tzinfo is None: raise ValueError('timestamp must be timezone-aware')
    return dt.astimezone(timezone.utc)

class OrderBookMonitor:
    def __init__(self, critical_ms=500.0, degraded_ms=100.0, max_age_ms=5000.0):
        self.critical_ms=critical_ms; self.degraded_ms=degraded_ms; self.max_age_ms=max_age_ms
    def evaluate(self, symbol, source_timestamp, received_timestamp, bids, asks, depth=None):
        codes=[]
        try: src=_ts(source_timestamp); rec=_ts(received_timestamp)
        except Exception:
            return MarketHealthEvent.create(symbol=symbol, source_timestamp=str(source_timestamp), received_timestamp=str(received_timestamp), status='INVALID', latency_ms=0, anomaly_codes=('INVALID_TIMESTAMP',))
        latency=(rec-src).total_seconds()*1000
        if latency < 0: codes.append('FUTURE_TIMESTAMP')
        if latency > self.max_age_ms: codes.append('STALE_BOOK')
        try:
            bids=list(bids); asks=list(asks)
            if not bids or not asks: codes.append('EMPTY_BOOK')
            if depth is not None and int(depth) != len(bids)+len(asks): codes.append('DEPTH_INCONSISTENT')
            bv=sum(float(x[1]) for x in bids); av=sum(float(x[1]) for x in asks)
            best_bid=float(bids[0][0]) if bids else 0; best_ask=float(asks[0][0]) if asks else 0
            spread=best_ask-best_bid
            if best_bid <= 0 or best_ask <= 0 or spread <= 0: codes.append('INVALID_SPREAD'); spread=0.0
            total=bv+av; imbalance=(bv-av)/total if total else 0.0
            depth_value=total
        except Exception:
            return MarketHealthEvent.create(symbol=symbol, source_timestamp=src.isoformat(), received_timestamp=rec.isoformat(), status='INVALID', latency_ms=max(latency,0), anomaly_codes=('INVALID_BOOK',))
        if latency >= self.critical_ms: codes.append('LATENCY_CRITICAL')
        elif latency >= self.degraded_ms: codes.append('LATENCY_DEGRADED')
        status='CRITICAL' if any(c in codes for c in ('FUTURE_TIMESTAMP','INVALID_SPREAD','LATENCY_CRITICAL')) else 'DEGRADED' if codes else 'OK'
        return MarketHealthEvent.create(symbol=symbol, source_timestamp=src.isoformat(), received_timestamp=rec.isoformat(), status=status, latency_ms=max(latency,0), depth=depth_value, bid_ask_imbalance=imbalance, spread=spread, bids=len(bids), asks=len(asks), anomaly_codes=codes)
