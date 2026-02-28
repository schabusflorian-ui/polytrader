"""
Flexible market data container for strategies.

Allows strategies to access any data source: OHLCV, orderbook, external APIs, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

import pandas as pd

from polytrader.core.models_polymarket import Market, OrderbookSnapshot, Outcome


@dataclass
class OHLCVConfig:
    """Configuration for OHLCV data loading."""
    
    timeframe: str = "1m"  # Timeframe (1m, 5m, 15m, 1h, 1d)
    limit: Optional[int] = 100  # Number of bars to load (None = all available)
    outcome_id: Optional[str] = None  # Specific outcome ID (None = primary outcome)


@dataclass
class MarketData:
    """Flexible market data container for strategy analysis.
    
    This container can hold any data source needed by strategies:
    - OHLCV price data (single or multiple timeframes)
    - Orderbook snapshots (current and history)
    - All outcomes for cross-outcome analysis
    - External API data (news, sentiment, etc.)
    - Pre-computed indicators
    
    Strategies can access any combination of these data sources.
    """

    market: Market
    """The market being analyzed."""
    
    ohlcv: Optional[pd.DataFrame] = None
    """OHLCV price data as pandas DataFrame.
    
    Expected columns: timestamp, open, high, low, close, volume
    For primary outcome (default).
    """
    
    ohlcv_by_outcome: Optional[dict[str, pd.DataFrame]] = None
    """OHLCV data for all outcomes.
    
    Key: outcome_id, Value: OHLCV DataFrame
    """
    
    ohlcv_by_timeframe: Optional[dict[str, pd.DataFrame]] = None
    """OHLCV data for multiple timeframes.
    
    Key: timeframe (e.g., "1m", "5m", "1h"), Value: OHLCV DataFrame
    """
    
    all_outcomes: Optional[list[Outcome]] = None
    """All outcomes for this market.
    
    Enables cross-outcome analysis, margin calculation, arbitrage detection.
    """
    
    orderbook: Optional[OrderbookSnapshot] = None
    """Current orderbook snapshot for primary outcome."""

    orderbook_is_proxy: bool = False
    """True when orderbook was derived from OHLCV data, not real orderbook.

    Strategies should reduce confidence or skip orderbook-dependent logic
    when this is True.  Proxy data has conservative depth estimates and
    spread derived from high-low range (wider than true bid-ask).
    """

    orderbook_by_outcome: Optional[dict[str, OrderbookSnapshot]] = None
    """Orderbook snapshots for all outcomes.
    
    Key: outcome_id, Value: OrderbookSnapshot
    """
    
    orderbook_history: Optional[list[OrderbookSnapshot]] = None
    """Historical orderbook snapshots.

    List of recent snapshots for spread analysis, liquidity tracking.
    """

    orderbook_snapshot: Optional[OrderbookSnapshot] = None
    """Point-in-time orderbook snapshot for backtest execution.

    Used by orderflow strategies that need exact historical orderbook state.
    In live trading, this is the same as `orderbook`.
    In backtests, this is the orderbook at the specific simulation timestamp.
    """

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

    # Intelligence data (NEW)
    intelligence: Optional[Any] = None
    """Market intelligence from intelligence service.
    
    Contains:
        - Quality score
        - Trading opportunities
        - Market efficiency metrics
        - Risk factors
    """

    historical_resolutions: Optional[list[dict[str, Any]]] = None
    """Historical resolved markets for calibration.
    
    List of similar resolved markets with outcomes.
    Critical for Value Hunter strategies.
    """

    market_quality: Optional[Any] = None
    """Market quality score from intelligence service.

    Detailed quality metrics including:
        - Liquidity score
        - Efficiency score
        - Volatility score
        - Spread score
    """

    factors: Optional[Any] = None
    """Computed market factors from FactorCalculator.

    Contains 30+ quantitative factors including:
        - Basic: liquidity_factor, volume_factor, time_to_close_factor
        - Trading behavior: smart_money_factor, whale_activity_factor
        - Microstructure: flow_imbalance_factor, orderbook_pressure_factor
        - Intelligence: sentiment_divergence, crowding_risk
        - Sharp money: steam_move_factor, reverse_line_factor

    Type: MarketFactors (from analytics.factors.factor_calculator)
    In backtests: Calculated at each timestamp using historical data
    In live trading: Calculated from real-time market activity
    """

    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """Timestamp when this data was collected."""
    
    # Backward compatibility for strategies expecting ohlcv_bars as a list
    ohlcv_bars: Optional[list] = None
    """Legacy OHLCV bars as list (for backward compatibility)."""