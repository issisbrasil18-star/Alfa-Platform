from backend.services.market.binance_public import (
    MarketDataError,
    MarketDataService,
    dataset_manifest,
)
from backend.services.market.coinbase_public import CoinbaseMarketService

__all__ = ["MarketDataService", "CoinbaseMarketService", "MarketDataError",
           "dataset_manifest", "market_service_from_env"]


def market_service_from_env(env=None) -> "MarketDataService":
    """Fonte de dados configurável: MARKET_DATA_SOURCE=binance|coinbase.

    Default binance (compatibilidade). No Brasil, onde api.binance.com
    responde 451, use coinbase (api.exchange.coinbase.com atende).
    Fonte inválida = fail-closed com ValueError, nunca silenciosamente.
    """
    import os
    env = env if env is not None else os.environ
    source = str(env.get("MARKET_DATA_SOURCE", "binance")).lower().strip()
    if source == "binance":
        from backend.services.market.binance_public import MarketDataService
        return MarketDataService()
    if source == "coinbase":
        from backend.services.market.coinbase_public import CoinbaseMarketService
        return CoinbaseMarketService()
    raise ValueError(
        f"MARKET_DATA_SOURCE inválido: {source!r} (use 'binance' ou 'coinbase')")
