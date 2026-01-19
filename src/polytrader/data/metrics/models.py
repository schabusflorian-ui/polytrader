"""
Domain models for market metrics.

Pydantic models representing calculated metrics for prediction markets.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class MarketMetrics(BaseModel):
    """Calculated metrics for a prediction market.
    
    Similar to fundamental ratios in stock trading (P/E, ROI, etc.),
    these metrics help identify value, risk, and opportunity in prediction markets.
    """

    # Identifiers
    market_id: str = Field(..., description="Market ID")
    outcome_id: Optional[str] = Field(None, description="Outcome ID (None for market-level metrics)")
    timestamp: datetime = Field(..., description="Timestamp when metrics were calculated")
    timeframe: str = Field(..., description="Timeframe (e.g., '5m', '1h', '1d')")
    
    # Liquidity Metrics
    spread_bps: Optional[Decimal] = Field(None, description="Bid-ask spread in basis points")
    liquidity_score: Optional[Decimal] = Field(None, description="0-100 score combining spread, depth, volume")
    market_depth: Optional[Decimal] = Field(None, description="Total size within 5% of mid price")
    market_impact_1k: Optional[Decimal] = Field(None, description="Price impact for $1000 trade")
    
    # Volatility Metrics
    atr_14: Optional[Decimal] = Field(None, description="14-period Average True Range")
    volatility_30d: Optional[Decimal] = Field(None, description="30-day annualized historical volatility")
    price_velocity: Optional[Decimal] = Field(None, description="Rate of price change")
    momentum_score: Optional[Decimal] = Field(None, description="Momentum score from -100 to +100")
    
    # Value Metrics (like P/E, ROI for prediction markets)
    implied_probability: Optional[Decimal] = Field(None, description="Market-implied probability from price")
    true_probability_estimate: Optional[Decimal] = Field(None, description="Model-estimated true probability")
    edge: Optional[Decimal] = Field(None, description="Expected edge: true_prob - implied_prob - costs")
    mispricing_score: Optional[Decimal] = Field(None, description="Confidence in mispricing (0-100)")
    value_ratio: Optional[Decimal] = Field(None, description="Like P/E: true_prob / implied_prob")
    
    # Efficiency Metrics
    information_ratio: Optional[Decimal] = Field(None, description="Signal to noise ratio")
    price_discovery_speed: Optional[Decimal] = Field(None, description="How fast price reflects new information")
    arbitrage_opportunity: Optional[Decimal] = Field(None, description="Cross-market arbitrage potential")
    
    # Risk Metrics
    var_95: Optional[Decimal] = Field(None, description="Value at Risk (95th percentile)")
    cvar_95: Optional[Decimal] = Field(None, description="Conditional VaR (expected loss beyond VaR)")
    sharpe_ratio: Optional[Decimal] = Field(None, description="Risk-adjusted return ratio")
    sortino_ratio: Optional[Decimal] = Field(None, description="Downside risk-adjusted return ratio")
    max_drawdown: Optional[Decimal] = Field(None, description="Maximum observed drawdown")
    kelly_fraction: Optional[Decimal] = Field(None, description="Optimal Kelly bet size")
    
    # Resolution Metrics
    calibration_accuracy: Optional[Decimal] = Field(None, description="Historical accuracy of predictions")
    category_win_rate: Optional[Decimal] = Field(None, description="Historical win rate for this category")
    resolution_confidence: Optional[Decimal] = Field(None, description="Confidence in predicted outcome")
    days_to_resolution: Optional[int] = Field(None, description="Days until market resolves")

    class Config:
        """Pydantic configuration."""
        frozen = False  # Mutable for calculation updates
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }
