"""
Flexible market data container for strategies.

Allows strategies to access any data source: OHLCV, orderbook, external APIs, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import pandas as pd

from polytrader.core.models_polymarket import Market, OrderbookSnapshot


@dataclass
class MarketData:
    """Flexible market data container for strategy analysis.
    
    This container can hold any data source needed by strategies:
    - OHLCV price data
    - Orderbook snapshots
    - External API data (news, sentiment, etc.)
    - Pre-computed indicators
    
    Strategies can access any combination of these data sources.
    """

    market: Market
    """The market being analyzed."""
    
    ohlcv: Optional[pd.DataFrame] = None
    """OHLCV price data as pandas DataFrame.
    
    Expected columns: timestamp, open, high, low, close, volume
    """
    
    orderbook: Optional[OrderbookSnapshot] = None
    """Current orderbook snapshot."""
    
    external_data: Optional[dict[str, Any]] = None
    """External data from APIs or other sources.
    
    Examples:
        - News sentiment scores
        - Social media volume
        - Custom API responses
        - ML model predictions
    """
    
    indicators: Optional[dict[str, float]] = None
    """Pre-computed technical indicators.
    
    Examples:
        - RSI, MACD, Bollinger Bands
        - Volatility measures
        - Volume indicators
    """
    
    timestamp: datetime = field(default_factory=datetime.utcnow)
    """Timestamp when this data was collected."""
