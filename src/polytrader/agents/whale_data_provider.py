"""
Whale Data Provider for Backtest Engine.

Provides historical whale position data during backtests, enabling accurate
replay of whale activity and testing of whale-following strategies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class WhalePosition:
    """Historical whale position at a specific point in time."""
    
    trader_address: str
    """Whale trader address."""
    
    market_id: str
    """Market identifier."""
    
    outcome_id: str
    """Outcome identifier."""
    
    shares: Decimal
    """Number of shares held."""
    
    entry_price: Optional[Decimal]
    """Entry price (if available)."""
    
    current_price: Decimal
    """Price at snapshot time."""
    
    position_value_usd: Decimal
    """USD value of position."""
    
    unrealized_pnl: Optional[Decimal]
    """Unrealized P&L at snapshot time."""
    
    trader_tier: str
    """Trader classification: whale, profitable, active."""
    
    snapshot_timestamp: datetime
    """When this snapshot was taken."""


class WhaleDataProvider:
    """
    Provides historical whale position data for backtests.
    
    Enables backtesting of whale-following strategies by replaying
    historical whale positions from the whale_position_snapshots table.
    """
    
    def __init__(self, session: AsyncSession):
        """Initialize whale data provider.
        
        Args:
            session: Database session for querying historical snapshots.
        """
        self.session = session
        self.logger = logger
        
        # Cache for performance
        self._position_cache: Dict[tuple, List[WhalePosition]] = {}
    
    async def get_whale_positions_at_time(
        self,
        market_id: str,
        timestamp: datetime,
        min_position_value: Decimal = Decimal("1000"),
        trader_tiers: List[str] = None
    ) -> List[WhalePosition]:
        """
        Get whale positions as they were at a specific timestamp.
        
        Queries whale_position_snapshots for positions active at the given time.
        Uses the most recent snapshot before or at the requested timestamp.
        
        Args:
            market_id: Market to query positions for.
            timestamp: Point in time to query (backtest timestamp).
            min_position_value: Minimum position value to include.
            trader_tiers: List of trader tiers to include (default: ['whale', 'profitable']).
            
        Returns:
            List of whale positions active at that time.
        """
        if trader_tiers is None:
            trader_tiers = ['whale', 'profitable']
        
        # Check cache
        cache_key = (market_id, timestamp, min_position_value, tuple(trader_tiers))
        if cache_key in self._position_cache:
            return self._position_cache[cache_key]
        
        try:
            # Query most recent snapshot at or before timestamp
            # Use a 6-hour window to account for snapshot intervals
            query = text("""
                WITH latest_snapshots AS (
                    SELECT DISTINCT ON (whale_address, outcome_id)
                        whale_address AS trader_address,
                        market_id,
                        outcome_id,
                        shares,
                        entry_price,
                        current_price,
                        position_value_usd,
                        unrealized_pnl,
                        trader_tier,
                        snapshot_timestamp
                    FROM whale_position_snapshots
                    WHERE market_id = :market_id
                      AND snapshot_timestamp <= :timestamp
                      AND snapshot_timestamp >= :timestamp - INTERVAL '6 hours'
                      AND trader_tier = ANY(:trader_tiers)
                      AND position_value_usd >= :min_position_value
                    ORDER BY whale_address, outcome_id, snapshot_timestamp DESC
                )
                SELECT * FROM latest_snapshots
                ORDER BY position_value_usd DESC
            """)
            
            result = await self.session.execute(query, {
                "market_id": market_id,
                "timestamp": timestamp,
                "trader_tiers": trader_tiers,
                "min_position_value": float(min_position_value)
            })
            
            rows = result.fetchall()
            
            positions = []
            for row in rows:
                position = WhalePosition(
                    trader_address=row.trader_address,
                    market_id=row.market_id,
                    outcome_id=row.outcome_id,
                    shares=Decimal(str(row.shares)),
                    entry_price=Decimal(str(row.entry_price)) if row.entry_price else None,
                    current_price=Decimal(str(row.current_price)),
                    position_value_usd=Decimal(str(row.position_value_usd)),
                    unrealized_pnl=Decimal(str(row.unrealized_pnl)) if row.unrealized_pnl else None,
                    trader_tier=row.trader_tier,
                    snapshot_timestamp=row.snapshot_timestamp
                )
                positions.append(position)
            
            # Cache result
            self._position_cache[cache_key] = positions
            
            self.logger.debug(
                "whale_positions_retrieved",
                market_id=market_id,
                timestamp=timestamp.isoformat(),
                positions_found=len(positions)
            )
            
            return positions
            
        except Exception as e:
            self.logger.error(
                "whale_positions_query_failed",
                market_id=market_id,
                timestamp=timestamp.isoformat(),
                error=str(e)
            )
            return []
    
    async def calculate_historical_factors(
        self,
        market_id: str,
        timestamp: datetime
    ) -> Dict[str, Optional[float]]:
        """
        Calculate whale-related factor scores as they were at a specific time.
        
        This recreates the smart_money_factor and whale_activity_factor
        using historical snapshot data for backtest accuracy.
        
        Args:
            market_id: Market to calculate factors for.
            timestamp: Point in time to calculate (backtest timestamp).
            
        Returns:
            Dictionary with 'smart_money_factor' and 'whale_activity_factor'.
        """
        try:
            # Get whale positions at this time
            positions = await self.get_whale_positions_at_time(market_id, timestamp)
            
            if not positions:
                return {
                    'smart_money_factor': 0.2,  # Base score
                    'whale_activity_factor': 0.0
                }
            
            # Calculate smart money factor (simplified version)
            # In real backtest, would query trader_performance_history for historical win rates
            whale_count = len(set(p.trader_address for p in positions))
            whale_count_score = min(whale_count / 5.0, 1.0)
            
            # Calculate whale activity factor
            total_whale_volume = sum(p.position_value_usd for p in positions)
            avg_whale_position = total_whale_volume / len(positions) if positions else 0
            
            # Normalize volume (>$100k = 1.0)
            volume_score = min(float(total_whale_volume) / 100000, 1.0)
            
            # Normalize position size (>$10k avg = 1.0)
            position_score = min(float(avg_whale_position) / 10000, 1.0)
            
            whale_activity_factor = (
                volume_score * 0.4 +
                position_score * 0.3 +
                whale_count_score * 0.3
            )
            
            # Smart money factor (would ideally use historical trader metrics)
            smart_money_factor = min(whale_count_score * 1.2, 1.0)
            
            return {
                'smart_money_factor': smart_money_factor,
                'whale_activity_factor': min(whale_activity_factor, 1.0)
            }
            
        except Exception as e:
            self.logger.error(
                "historical_factor_calculation_failed",
                market_id=market_id,
                timestamp=timestamp.isoformat(),
                error=str(e)
            )
            return {
                'smart_money_factor': 0.5,  # Neutral if error
                'whale_activity_factor': 0.5
            }
    
    async def enrich_backtest_context_with_whale_factors(
        self,
        market_id: str,
        timestamp: datetime,
        factor_scores: Optional[MarketFactors]
    ) -> MarketFactors:
        """
        Enrich existing factor scores with historical whale factors for backtest.
        
        Args:
            market_id: Market identifier.
            timestamp: Backtest timestamp.
            factor_scores: Existing factor scores (may be None).
            
        Returns:
            MarketFactors with whale factors populated from historical data.
        """
        # Calculate historical whale factors
        whale_factors = await self.calculate_historical_factors(market_id, timestamp)
        
        # If no existing factors, create new with whale data
        if factor_scores is None:
            # Return minimal factors with just whale data
            # (would ideally create full MarketFactors, but that requires more data)
            self.logger.debug(
                "creating_minimal_factors_with_whale_data",
                market_id=market_id
            )
            # Note: This is a simplified version. In production, would create
            # a proper MarketFactors object with all fields.
            return whale_factors
        
        # Update existing factors with historical whale data
        factor_scores.smart_money_factor = whale_factors['smart_money_factor']
        factor_scores.whale_activity_factor = whale_factors['whale_activity_factor']
        
        return factor_scores
    
    def clear_cache(self):
        """Clear the position cache (e.g., between backtest runs)."""
        self._position_cache.clear()
        self.logger.debug("whale_position_cache_cleared")
