# QSX-AOS RC 1.1 — Institutional Quant Validation

Status: PAPER ONLY / READ ONLY

## Scope
- Binance public Spot market data only
- Closed candles M5/M15/M30/H1/H4/D1
- Dataset hash and source lineage
- ADX/EMA regime classification
- EMA + RSI + ADX + OBV confluence evidence
- Institutional metric helpers and Buy & Hold benchmark
- Research-only Quant Alpha Engine integration
- No exchange trading credentials
- No order submission
- No real capital

## Safety invariant
`live_trading_enabled` remains false. No module introduced in this release can enable live trading.

## Test result
47 passed; compileall successful.
