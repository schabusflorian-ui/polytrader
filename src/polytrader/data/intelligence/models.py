"""
Data models for intelligence service.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional


class OpportunityType(str, Enum):
    """Types of trading opportunities."""

    ARBITRAGE = "arbitrage"
    MISPRICING = "mispricing"
    MOMENTUM = "momentum"
    MEAN_REVERSION = "mean_reversion"
    LIQUIDITY = "liquidity"
    VOLATILITY = "volatility"
    WHALE_FOLLOWING = "whale_following"  # NEW: Following whale traders
    INSIDER_ACTIVITY = "insider_activity"  # NEW: Detected insider patterns


class PriceTrend(str, Enum):
    """Price trend direction."""

    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"


@dataclass
class MarketQualityScore:
    """Market quality assessment."""

    market_id: str
    quality_score: float  # 0-1, overall tradability
    liquidity_score: float  # 0-1, based on liquidity depth
    efficiency_score: float  # 0-1, how well-priced
    volatility_score: float  # 0-1, appropriate volatility
    spread_score: float  # 0-1, tight spreads
    volume_score: float  # 0-1, sufficient volume
    timestamp: datetime
    components: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Ensure timestamp is set."""
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc)


@dataclass
class TradingOpportunity:
    """A detected trading opportunity."""

    opportunity_id: str
    type: OpportunityType
    market_id: str
    outcome_id: str
    confidence: float  # 0-1
    expected_edge: float  # Expected profit percentage
    recommended_side: str  # "buy" or "sell"
    current_price: float
    fair_value: Optional[float] = None
    reasons: list[str] = field(default_factory=list)
    detected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class MarketIntelligence:
    """Comprehensive market intelligence."""

    market_id: str
    quality_score: float  # 0-1, how tradable
    liquidity_score: float  # 0-1
    efficiency_score: float  # 0-1, how well-priced
    volatility: float  # Daily volatility
    spread: float  # Bid-ask spread
    volume_24h: float  # 24h volume
    liquidity: float  # Total liquidity
    price_trend: PriceTrend
    last_updated: datetime
    opportunities: list[TradingOpportunity] = field(default_factory=list)
    risk_factors: list[str] = field(default_factory=list)
    structural_features: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    
    # NEW: Whale activity data
    whale_activity: Optional[WhaleActivity] = None
    insider_risk: Optional[InsiderRisk] = None

    def __post_init__(self) -> None:
        """Ensure timestamp is set."""
        if not self.last_updated:
            self.last_updated = datetime.now(timezone.utc)


@dataclass
class WhaleActivity:
    """Whale activity summary for a market."""
    
    active_whale_count: int  # Number of whales with positions
    total_whale_volume: Decimal  # Combined whale position value
    net_whale_flow_24h: Decimal  # Net whale buys - sells (24h)
    whale_direction: Optional[str]  # "BUY", "SELL", "MIXED", None
    top_whale_conviction: Optional[float] = None  # 0-1, largest position as % of whale's portfolio
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class InsiderRisk:
    """Insider trading risk assessment."""
    
    risk_level: str  # "low", "medium", "high", "critical"
    suspicious_trader_count: int  # Traders with insider_score > 0.7
    recent_prenews_positioning: bool  # Large positions in last 48h before resolution
    confidence: float  # 0-1
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class MarketLifecycleState:
    """Tracks market lifecycle state for intelligence."""

    market_id: str
    current_state: str  # "new", "active", "closing", "resolved"
    previous_state: Optional[str] = None
    state_changed_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    days_until_close: Optional[float] = None
    last_activity_at: Optional[datetime] = None
    activity_level: str = "unknown"  # "high", "medium", "low", "dormant"


@dataclass
class IntelligenceSnapshot:
    """Historical snapshot of intelligence for backtesting."""

    snapshot_id: str
    market_id: str
    timestamp: datetime
    intelligence: MarketIntelligence
    quality_score: MarketQualityScore
    opportunities: list[TradingOpportunity]


@dataclass
class MarketQuery:
    """Query parameters for searching markets."""

    categories: Optional[list[str]] = None
    min_quality_score: Optional[float] = None
    min_liquidity: Optional[float] = None
    min_volume_24h: Optional[float] = None
    max_spread: Optional[float] = None
    opportunity_types: Optional[list[OpportunityType]] = None
    price_trend: Optional[PriceTrend] = None
    max_time_to_close_hours: Optional[int] = None
    min_time_to_close_hours: Optional[int] = None
    limit: int = 100
    offset: int = 0
