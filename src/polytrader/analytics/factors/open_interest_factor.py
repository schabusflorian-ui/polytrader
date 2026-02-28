"""
Open Interest Factor for Polymarket Markets.

Uses the Polymarket OI subgraph to calculate open interest-based factors:
- OI Change Rate: Rate of change in open interest (momentum indicator)
- OI/Volume Ratio: Open interest relative to trading volume
- OI Concentration: How concentrated OI is relative to market cap
- Crowding Score: High OI in one direction may indicate crowded trade

These factors help with:
- Position sizing (reduce size in crowded markets)
- Regime detection (high OI = strong conviction)
- Contrarian signals (extreme OI may precede reversals)
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional

from pydantic import BaseModel

from polytrader.core.logging import get_logger
from polytrader.data.polymarket.subgraph_client import (
    MarketOpenInterest,
    GlobalOpenInterest,
    PolymarketSubgraphClient,
    get_subgraph_client,
)

logger = get_logger(__name__)


# ============================================================================
# Data Models
# ============================================================================


@dataclass
class OpenInterestSnapshot:
    """Point-in-time snapshot of open interest."""
    
    condition_id: str
    timestamp: datetime
    amount_usd: Decimal
    global_oi_usd: Optional[Decimal] = None
    
    @property
    def market_share_pct(self) -> float:
        """Market's share of global OI as percentage."""
        if self.global_oi_usd and self.global_oi_usd > 0:
            return float(self.amount_usd / self.global_oi_usd * 100)
        return 0.0


@dataclass
class OpenInterestFactors:
    """Calculated OI factors for a market."""
    
    condition_id: str
    timestamp: datetime
    
    # Raw values
    current_oi_usd: Decimal
    global_oi_usd: Decimal
    
    # Calculated factors
    oi_change_rate_1h: float  # % change in last hour
    oi_change_rate_24h: float  # % change in last 24 hours
    oi_concentration: float  # Market's share of global OI (0-1)
    oi_volume_ratio: Optional[float]  # OI / 24h volume
    crowding_score: float  # How crowded the trade appears (0-1)
    
    # Interpretation
    is_crowded: bool  # True if crowding_score > 0.7
    trend_direction: str  # "INCREASING", "DECREASING", "STABLE"

    # Data availability — False when subgraph is unavailable and values are defaults
    data_available: bool = True

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "condition_id": self.condition_id,
            "timestamp": self.timestamp.isoformat(),
            "current_oi_usd": float(self.current_oi_usd),
            "global_oi_usd": float(self.global_oi_usd),
            "oi_change_rate_1h": self.oi_change_rate_1h,
            "oi_change_rate_24h": self.oi_change_rate_24h,
            "oi_concentration": self.oi_concentration,
            "oi_volume_ratio": self.oi_volume_ratio,
            "crowding_score": self.crowding_score,
            "is_crowded": self.is_crowded,
            "trend_direction": self.trend_direction,
            "data_available": self.data_available,
        }


class OpenInterestFactorSignal(BaseModel):
    """Trading signal derived from OI factors."""
    
    condition_id: str
    timestamp: datetime
    
    # Signal strength (-1 to 1, negative = bearish, positive = bullish)
    signal_strength: float
    
    # Signal components
    momentum_signal: float  # Based on OI change rate
    contrarian_signal: float  # Based on crowding (high crowding = contrarian)
    conviction_signal: float  # Based on OI level (high OI = conviction)
    
    # Confidence in the signal (0 to 1)
    confidence: float
    
    # Risk adjustment factor (reduce position size if crowded)
    position_size_multiplier: float
    
    class Config:
        arbitrary_types_allowed = True


# ============================================================================
# Open Interest Factor Calculator
# ============================================================================


class OpenInterestFactor:
    """Calculate open interest factors from Polymarket subgraph data.
    
    Provides:
    - Real-time OI monitoring via subgraph
    - Historical OI snapshots for backtesting
    - Factor calculations for trading signals
    
    Usage:
        ```python
        factor = OpenInterestFactor()
        
        # Get current factors for a market
        factors = await factor.get_factors("0x1234...")
        print(f"OI: ${factors.current_oi_usd}, Crowding: {factors.crowding_score}")
        
        # Get trading signal
        signal = await factor.get_signal("0x1234...", current_price=0.65)
        print(f"Signal: {signal.signal_strength}, Size mult: {signal.position_size_multiplier}")
        ```
    """
    
    # Thresholds for factor interpretation
    HIGH_CONCENTRATION_THRESHOLD = 0.05  # 5% of global OI is high concentration
    CROWDED_THRESHOLD = 0.7  # Crowding score above this is "crowded"
    OI_CHANGE_MOMENTUM_THRESHOLD = 0.1  # 10% change is significant
    
    def __init__(
        self,
        subgraph_client: Optional[PolymarketSubgraphClient] = None,
        cache_ttl_seconds: int = 300,
    ):
        """Initialize OI factor calculator.
        
        Args:
            subgraph_client: Subgraph client (creates from settings if None).
            cache_ttl_seconds: Cache TTL for OI data.
        """
        self._subgraph_client = subgraph_client
        self.cache_ttl = timedelta(seconds=cache_ttl_seconds)
        
        # Cache for OI snapshots
        self._oi_cache: Dict[str, tuple[datetime, MarketOpenInterest]] = {}
        self._global_oi_cache: Optional[tuple[datetime, GlobalOpenInterest]] = None
        
        # Historical snapshots for rate calculations
        self._historical_snapshots: Dict[str, List[OpenInterestSnapshot]] = {}
    
    @property
    def subgraph_client(self) -> PolymarketSubgraphClient:
        """Get or create subgraph client."""
        if self._subgraph_client is None:
            self._subgraph_client = get_subgraph_client()
        return self._subgraph_client
    
    async def _get_market_oi(self, condition_id: str) -> Optional[MarketOpenInterest]:
        """Get market OI with caching.
        
        Args:
            condition_id: Market condition ID.
            
        Returns:
            MarketOpenInterest or None.
        """
        now = datetime.now(timezone.utc)
        
        # Check cache
        if condition_id in self._oi_cache:
            cached_at, cached_oi = self._oi_cache[condition_id]
            if now - cached_at < self.cache_ttl:
                return cached_oi
        
        # Fetch from subgraph
        try:
            results = await self.subgraph_client.query_market_open_interest(
                condition_id=condition_id,
                limit=1,
            )
            if results:
                self._oi_cache[condition_id] = (now, results[0])
                return results[0]
            return None
        except Exception as e:
            logger.warning("market_oi_fetch_failed", condition_id=condition_id[:10], error=str(e))
            return None
    
    async def _get_global_oi(self) -> Optional[GlobalOpenInterest]:
        """Get global OI with caching.
        
        Returns:
            GlobalOpenInterest or None.
        """
        now = datetime.now(timezone.utc)
        
        # Check cache
        if self._global_oi_cache:
            cached_at, cached_oi = self._global_oi_cache
            if now - cached_at < self.cache_ttl:
                return cached_oi
        
        # Fetch from subgraph
        try:
            result = await self.subgraph_client.query_global_open_interest()
            if result:
                self._global_oi_cache = (now, result)
            return result
        except Exception as e:
            logger.warning("global_oi_fetch_failed", error=str(e))
            return None
    
    def _record_snapshot(self, condition_id: str, snapshot: OpenInterestSnapshot) -> None:
        """Record historical snapshot for rate calculations.
        
        Args:
            condition_id: Market condition ID.
            snapshot: OI snapshot to record.
        """
        if condition_id not in self._historical_snapshots:
            self._historical_snapshots[condition_id] = []
        
        self._historical_snapshots[condition_id].append(snapshot)
        
        # Keep only last 48 hours of snapshots
        cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
        self._historical_snapshots[condition_id] = [
            s for s in self._historical_snapshots[condition_id]
            if s.timestamp > cutoff
        ]
    
    def _calculate_change_rate(
        self,
        condition_id: str,
        current_oi: Decimal,
        lookback_hours: int,
    ) -> float:
        """Calculate OI change rate over lookback period.
        
        Args:
            condition_id: Market condition ID.
            current_oi: Current OI value.
            lookback_hours: Hours to look back.
            
        Returns:
            Percentage change (-1 to inf).
        """
        if condition_id not in self._historical_snapshots:
            return 0.0
        
        snapshots = self._historical_snapshots[condition_id]
        if not snapshots:
            return 0.0
        
        # Find snapshot closest to lookback time
        cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        historical_snapshots = [s for s in snapshots if s.timestamp <= cutoff]
        
        if not historical_snapshots:
            return 0.0
        
        # Get the most recent one before cutoff
        historical = max(historical_snapshots, key=lambda s: s.timestamp)
        
        if historical.amount_usd == 0:
            return 0.0 if current_oi == 0 else 1.0
        
        return float((current_oi - historical.amount_usd) / historical.amount_usd)
    
    def _calculate_crowding_score(
        self,
        oi_concentration: float,
        oi_change_rate_24h: float,
        current_price: Optional[float] = None,
    ) -> float:
        """Calculate crowding score (0-1).
        
        High crowding indicates:
        - Many traders on same side
        - Potential for squeeze if wrong
        - Lower expected edge
        
        Args:
            oi_concentration: Market's share of global OI.
            oi_change_rate_24h: 24h change rate.
            current_price: Current market price (0-1 for binary).
            
        Returns:
            Crowding score (0-1).
        """
        score = 0.0
        
        # High concentration increases crowding
        if oi_concentration > self.HIGH_CONCENTRATION_THRESHOLD:
            concentration_contrib = min(oi_concentration / 0.2, 1.0) * 0.4
            score += concentration_contrib
        
        # Rapid OI increase indicates crowding
        if oi_change_rate_24h > self.OI_CHANGE_MOMENTUM_THRESHOLD:
            momentum_contrib = min(oi_change_rate_24h / 0.5, 1.0) * 0.3
            score += momentum_contrib
        
        # Extreme prices indicate one-sided market
        if current_price is not None:
            # Distance from 0.5 indicates conviction
            price_extremity = abs(current_price - 0.5) * 2  # 0-1 scale
            if price_extremity > 0.7:  # Price above 0.85 or below 0.15
                score += price_extremity * 0.3
        
        return min(score, 1.0)
    
    async def get_factors(
        self,
        condition_id: str,
        volume_24h: Optional[Decimal] = None,
        current_price: Optional[float] = None,
    ) -> Optional[OpenInterestFactors]:
        """Get calculated OI factors for a market.

        Args:
            condition_id: Market condition ID (must be 0x-prefixed Ethereum hex).
            volume_24h: Optional 24h volume for OI/volume ratio.
            current_price: Optional current price for crowding calc.

        Returns:
            OpenInterestFactors or None if data unavailable.
        """
        # Validate condition_id format (must be 0x-prefixed hex, typically 66 chars)
        # This catches cases where market.id (UUID/numeric) was incorrectly passed
        if not condition_id or not condition_id.startswith('0x'):
            logger.debug(
                "invalid_condition_id_format",
                condition_id=str(condition_id)[:20] if condition_id else "None",
                reason="must be 0x-prefixed hex",
            )
            return None

        logger.debug("calculating_oi_factors", condition_id=condition_id[:10] + "...")

        # Fetch current OI
        market_oi = await self._get_market_oi(condition_id)
        global_oi = await self._get_global_oi()

        if not market_oi:
            logger.warning(
                "no_market_oi",
                condition_id=condition_id[:16] if condition_id else "None",
                condition_id_length=len(condition_id) if condition_id else 0,
            )
            # Return conservative defaults instead of None so downstream
            # systems use reduced position sizes rather than ignoring OI entirely
            return OpenInterestFactors(
                condition_id=condition_id,
                timestamp=datetime.now(timezone.utc),
                current_oi_usd=Decimal(0),
                global_oi_usd=Decimal(0),
                oi_change_rate_1h=0.0,
                oi_change_rate_24h=0.0,
                oi_concentration=0.0,
                oi_volume_ratio=None,
                crowding_score=0.5,  # Neutral — assume unknown crowding
                is_crowded=False,
                trend_direction="STABLE",
                data_available=False,
            )
        
        now = datetime.now(timezone.utc)
        current_oi = market_oi.amount_usd
        global_oi_usd = global_oi.amount_usd if global_oi else Decimal(0)
        
        # Record snapshot
        snapshot = OpenInterestSnapshot(
            condition_id=condition_id,
            timestamp=now,
            amount_usd=current_oi,
            global_oi_usd=global_oi_usd,
        )
        self._record_snapshot(condition_id, snapshot)
        
        # Calculate factors
        oi_change_1h = self._calculate_change_rate(condition_id, current_oi, 1)
        oi_change_24h = self._calculate_change_rate(condition_id, current_oi, 24)
        
        # Concentration (market share of global OI)
        oi_concentration = float(current_oi / global_oi_usd) if global_oi_usd > 0 else 0
        
        # OI/Volume ratio
        oi_volume_ratio = None
        if volume_24h and volume_24h > 0:
            oi_volume_ratio = float(current_oi / volume_24h)
        
        # Crowding score
        crowding_score = self._calculate_crowding_score(
            oi_concentration, oi_change_24h, current_price
        )
        
        # Determine trend
        if oi_change_24h > 0.05:
            trend = "INCREASING"
        elif oi_change_24h < -0.05:
            trend = "DECREASING"
        else:
            trend = "STABLE"
        
        factors = OpenInterestFactors(
            condition_id=condition_id,
            timestamp=now,
            current_oi_usd=current_oi,
            global_oi_usd=global_oi_usd,
            oi_change_rate_1h=oi_change_1h,
            oi_change_rate_24h=oi_change_24h,
            oi_concentration=oi_concentration,
            oi_volume_ratio=oi_volume_ratio,
            crowding_score=crowding_score,
            is_crowded=crowding_score > self.CROWDED_THRESHOLD,
            trend_direction=trend,
        )
        
        logger.debug(
            "oi_factors_calculated",
            condition_id=condition_id[:10],
            oi_usd=float(current_oi),
            crowding=crowding_score,
            trend=trend,
        )
        
        return factors
    
    async def get_signal(
        self,
        condition_id: str,
        current_price: float,
        volume_24h: Optional[Decimal] = None,
    ) -> Optional[OpenInterestFactorSignal]:
        """Get trading signal from OI factors.
        
        Args:
            condition_id: Market condition ID.
            current_price: Current market price (0-1).
            volume_24h: Optional 24h volume.
            
        Returns:
            OpenInterestFactorSignal or None.
        """
        factors = await self.get_factors(condition_id, volume_24h, current_price)
        
        if not factors:
            return None
        
        # Momentum signal: positive change rate = bullish momentum
        momentum_signal = min(max(factors.oi_change_rate_24h * 2, -1), 1)
        
        # Contrarian signal: high crowding = potential for reversal
        # If crowded and price is extreme, lean contrarian
        contrarian_signal = 0.0
        if factors.is_crowded:
            if current_price > 0.8:
                contrarian_signal = -0.5  # Crowded long, lean short
            elif current_price < 0.2:
                contrarian_signal = 0.5  # Crowded short, lean long
        
        # Conviction signal: high OI = market conviction
        conviction_signal = min(factors.oi_concentration * 10, 1)
        
        # Combined signal (weighted average)
        signal_strength = (
            momentum_signal * 0.4 +
            contrarian_signal * 0.3 +
            conviction_signal * 0.3
        )
        
        # Confidence based on data quality
        confidence = 0.5  # Base confidence
        if not factors.data_available:
            confidence = 0.1  # Heavily penalize when subgraph data is unavailable
        else:
            if factors.oi_volume_ratio and factors.oi_volume_ratio > 2:
                confidence += 0.2  # High OI/volume = more reliable
            if len(self._historical_snapshots.get(condition_id, [])) > 10:
                confidence += 0.2  # More historical data = more reliable
        confidence = min(confidence, 1.0)

        # Position size multiplier (reduce in crowded markets or when data unavailable)
        if not factors.data_available:
            position_size_multiplier = 0.5  # Conservative half-size when OI unknown
        elif factors.is_crowded:
            position_size_multiplier = 0.5  # Cut size in half
        elif factors.crowding_score > 0.5:
            position_size_multiplier = 0.75
        else:
            position_size_multiplier = 1.0
        
        return OpenInterestFactorSignal(
            condition_id=condition_id,
            timestamp=datetime.now(timezone.utc),
            signal_strength=signal_strength,
            momentum_signal=momentum_signal,
            contrarian_signal=contrarian_signal,
            conviction_signal=conviction_signal,
            confidence=confidence,
            position_size_multiplier=position_size_multiplier,
        )
    
    async def get_top_oi_markets(self, limit: int = 20) -> List[MarketOpenInterest]:
        """Get markets with highest open interest.
        
        Args:
            limit: Max markets to return.
            
        Returns:
            List of MarketOpenInterest sorted by OI descending.
        """
        try:
            results = await self.subgraph_client.query_market_open_interest(limit=limit)
            return results
        except Exception as e:
            logger.error("top_oi_markets_failed", error=str(e))
            return []
    
    async def close(self):
        """Close resources."""
        if self._subgraph_client:
            await self._subgraph_client.close()


# ============================================================================
# Convenience Functions
# ============================================================================


async def get_market_oi_factors(
    condition_id: str,
    volume_24h: Optional[Decimal] = None,
    current_price: Optional[float] = None,
) -> Optional[OpenInterestFactors]:
    """Quick function to get OI factors for a market.
    
    Args:
        condition_id: Market condition ID.
        volume_24h: Optional 24h volume.
        current_price: Optional current price.
        
    Returns:
        OpenInterestFactors or None.
    """
    factor = OpenInterestFactor()
    try:
        return await factor.get_factors(condition_id, volume_24h, current_price)
    finally:
        await factor.close()


async def get_oi_trading_signal(
    condition_id: str,
    current_price: float,
    volume_24h: Optional[Decimal] = None,
) -> Optional[OpenInterestFactorSignal]:
    """Quick function to get OI-based trading signal.
    
    Args:
        condition_id: Market condition ID.
        current_price: Current market price.
        volume_24h: Optional 24h volume.
        
    Returns:
        OpenInterestFactorSignal or None.
    """
    factor = OpenInterestFactor()
    try:
        return await factor.get_signal(condition_id, current_price, volume_24h)
    finally:
        await factor.close()
