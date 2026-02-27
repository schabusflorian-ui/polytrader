"""
Market Success Tracker Service.

Tracks which markets are profitable to trade, analyzes trader distribution,
and calculates market quality metrics.

Key Use Cases:
- Factor Analysis: market_profitability_factor calculation
- Strategy Selection: Identify which market types perform best
- Risk Management: Avoid low-quality markets
- Market Research: Understand market characteristics
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class MarketSuccess:
    """Success metrics for a single market."""
    
    market_id: str
    
    # Trader participation
    total_traders: int = 0
    unique_traders: int = 0
    whale_traders: int = 0
    profitable_traders: int = 0
    losing_traders: int = 0
    
    # P&L distribution
    avg_trader_pnl: Decimal = Decimal("0")
    median_trader_pnl: Decimal = Decimal("0")
    stddev_trader_pnl: Decimal = Decimal("0")
    max_trader_profit: Optional[Decimal] = None
    max_trader_loss: Optional[Decimal] = None
    
    # Volume analysis
    total_volume: Decimal = Decimal("0")
    whale_volume: Decimal = Decimal("0")
    whale_volume_pct: float = 0.0
    retail_volume_pct: float = 0.0
    
    # Quality indicators
    resolution_date: Optional[datetime] = None
    resolution_quality_score: float = 1.0  # Default to perfect
    was_disputed: bool = False
    dispute_duration_hours: Optional[int] = None
    manipulation_score: float = 0.0  # Default to no manipulation
    price_manipulation_events: int = 0
    
    # Trading difficulty
    sharpe_ratio: Optional[float] = None
    profit_factor: Optional[float] = None
    win_rate_all_traders: Optional[float] = None


@dataclass
class WhaleActivity:
    """Whale activity in a specific market."""
    
    market_id: str
    whale_count: int = 0
    whale_buy_volume: Decimal = Decimal("0")
    whale_sell_volume: Decimal = Decimal("0")
    whale_net_position: Decimal = Decimal("0")
    whale_win_rate: Optional[float] = None
    avg_whale_pnl: Decimal = Decimal("0")


class MarketSuccessTracker:
    """
    Service for tracking market profitability and quality.
    
    This service analyzes:
    1. Which markets are profitable to trade
    2. Trader distribution (whales vs retail)
    3. Market quality (resolution accuracy, manipulation risk)
    4. Trading difficulty (Sharpe ratio, win rates)
    
    NOTE: Like TraderProfiler, this service can only analyze OUR TRADES,
    not all Polymarket activity. We'll supplement with:
    - Market-level data (liquidity, volume from API)
    - Price behavior analysis (for manipulation detection)
    - Resolution tracking (for quality scores)
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the MarketSuccessTracker.
        
        Args:
            session: SQLAlchemy async session for database access
        """
        self.session = session
        self.logger = logger
    
    async def analyze_market_profitability(
        self,
        market_id: str,
        lookback_days: int = 90
    ) -> MarketSuccess:
        """
        Analyze profitability metrics for a specific market.
        
        Args:
            market_id: Market ID to analyze
            lookback_days: Days of history to consider
            
        Returns:
            MarketSuccess with calculated metrics
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Query trader activity in this market
        query = text("""
            SELECT 
                COUNT(DISTINCT t.broker_trade_id) as unique_traders,
                COUNT(*) as total_trades,
                SUM(t.quantity * t.price) as total_volume,
                AVG((t.price - pos.entry_price) * t.quantity) as avg_pnl,
                STDDEV((t.price - pos.entry_price) * t.quantity) as stddev_pnl,
                MAX((t.price - pos.entry_price) * t.quantity) as max_profit,
                MIN((t.price - pos.entry_price) * t.quantity) as max_loss,
                SUM(CASE WHEN (t.price - pos.entry_price) * t.quantity > 0 THEN 1 ELSE 0 END) as profitable_trades
            FROM trades t
            LEFT JOIN positions pos ON t.market_id = pos.market_id
            WHERE t.market_id = :market_id
              AND t.timestamp >= :cutoff_date
        """)
        
        result = await self.session.execute(
            query,
            {"market_id": market_id, "cutoff_date": cutoff_date}
        )
        row = result.fetchone()
        
        if not row or row.unique_traders == 0:
            self.logger.warning("no_market_activity", market_id=market_id)
            return MarketSuccess(market_id=market_id)
        
        # Calculate metrics
        unique_traders = row.unique_traders or 0
        profitable_traders = row.profitable_trades or 0
        losing_traders = unique_traders - profitable_traders
        win_rate = profitable_traders / unique_traders if unique_traders > 0 else None
        
        # Build success metrics
        success = MarketSuccess(
            market_id=market_id,
            total_traders=unique_traders,
            unique_traders=unique_traders,
            profitable_traders=profitable_traders,
            losing_traders=losing_traders,
            avg_trader_pnl=Decimal(str(row.avg_pnl or 0)),
            stddev_trader_pnl=Decimal(str(row.stddev_pnl or 0)),
            max_trader_profit=Decimal(str(row.max_profit)) if row.max_profit else None,
            max_trader_loss=Decimal(str(row.max_loss)) if row.max_loss else None,
            total_volume=Decimal(str(row.total_volume or 0)),
            win_rate_all_traders=win_rate
        )
        
        # Calculate Sharpe ratio if we have enough data
        if row.avg_pnl and row.stddev_pnl and row.stddev_pnl > 0:
            success.sharpe_ratio = float(row.avg_pnl) / float(row.stddev_pnl)
        
        # Get market resolution info
        resolution_info = await self._get_resolution_info(market_id)
        if resolution_info:
            success.resolution_date = resolution_info.get("resolution_date")
            success.was_disputed = resolution_info.get("was_disputed", False)
            success.resolution_quality_score = await self._calculate_resolution_quality(market_id)
        
        return success
    
    async def calculate_trader_distribution(self, market_id: str) -> Dict:
        """
        Calculate distribution of trader types in a market.
        
        Args:
            market_id: Market ID to analyze
            
        Returns:
            Dict with trader distribution metrics
        """
        query = text("""
            SELECT 
                tp.trader_tier,
                COUNT(*) as trader_count,
                SUM(t.quantity * t.price) as volume,
                AVG(tp.win_rate) as avg_win_rate
            FROM trades t
            JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
            WHERE t.market_id = :market_id
            GROUP BY tp.trader_tier
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        
        distribution = {}
        total_volume = Decimal("0")
        
        for row in result.fetchall():
            tier = row.trader_tier or "unknown"
            volume = Decimal(str(row.volume or 0))
            distribution[tier] = {
                "count": row.trader_count,
                "volume": float(volume),
                "avg_win_rate": float(row.avg_win_rate or 0)
            }
            total_volume += volume
        
        # Calculate percentages
        for tier in distribution:
            if total_volume > 0:
                distribution[tier]["volume_pct"] = float(distribution[tier]["volume"]) / float(total_volume) * 100
            else:
                distribution[tier]["volume_pct"] = 0
        
        return distribution
    
    async def identify_whale_activity(self, market_id: str) -> WhaleActivity:
        """
        Identify whale activity in a specific market.
        
        Args:
            market_id: Market ID to analyze
            
        Returns:
            WhaleActivity metrics
        """
        query = text("""
            SELECT 
                COUNT(DISTINCT tp.trader_id) as whale_count,
                SUM(CASE WHEN t.side = 'BUY' THEN t.quantity * t.price ELSE 0 END) as buy_volume,
                SUM(CASE WHEN t.side = 'SELL' THEN t.quantity * t.price ELSE 0 END) as sell_volume,
                AVG(tp.win_rate) as avg_win_rate,
                AVG(tp.total_pnl) as avg_pnl
            FROM trades t
            JOIN trader_profiles tp ON t.broker_trade_id = tp.trader_id
            WHERE t.market_id = :market_id
              AND tp.trader_tier = 'whale'
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        row = result.fetchone()
        
        if not row or row.whale_count == 0:
            return WhaleActivity(market_id=market_id)
        
        buy_volume = Decimal(str(row.buy_volume or 0))
        sell_volume = Decimal(str(row.sell_volume or 0))
        
        return WhaleActivity(
            market_id=market_id,
            whale_count=row.whale_count,
            whale_buy_volume=buy_volume,
            whale_sell_volume=sell_volume,
            whale_net_position=buy_volume - sell_volume,
            whale_win_rate=float(row.avg_win_rate) if row.avg_win_rate else None,
            avg_whale_pnl=Decimal(str(row.avg_pnl or 0))
        )
    
    async def update_market_success_metrics(self, market_id: str) -> None:
        """
        Update market success metrics in database.
        
        Args:
            market_id: Market ID to update
        """
        success = await self.analyze_market_profitability(market_id)
        whale_activity = await self.identify_whale_activity(market_id)
        
        # Calculate whale volume percentage
        whale_volume_pct = 0.0
        if success.total_volume > 0:
            whale_volume_pct = float(whale_activity.whale_buy_volume + whale_activity.whale_sell_volume) / float(success.total_volume) * 100
        
        retail_volume_pct = 100.0 - whale_volume_pct if whale_volume_pct <= 100 else 0.0
        
        # Save to database
        query = text("""
            INSERT INTO market_success_metrics (
                market_id, total_traders, unique_traders, whale_traders,
                profitable_traders, losing_traders,
                avg_trader_pnl, median_trader_pnl, stddev_trader_pnl,
                max_trader_profit, max_trader_loss,
                total_volume, whale_volume, whale_volume_pct, retail_volume_pct,
                resolution_date, resolution_quality_score, was_disputed,
                dispute_duration_hours, manipulation_score, price_manipulation_events,
                sharpe_ratio, profit_factor, win_rate_all_traders,
                calculation_date, updated_at
            ) VALUES (
                :market_id, :total_traders, :unique_traders, :whale_traders,
                :profitable_traders, :losing_traders,
                :avg_trader_pnl, :median_trader_pnl, :stddev_trader_pnl,
                :max_trader_profit, :max_trader_loss,
                :total_volume, :whale_volume, :whale_volume_pct, :retail_volume_pct,
                :resolution_date, :resolution_quality_score, :was_disputed,
                :dispute_duration_hours, :manipulation_score, :price_manipulation_events,
                :sharpe_ratio, :profit_factor, :win_rate_all_traders,
                NOW(), NOW()
            )
            ON CONFLICT (market_id) DO UPDATE SET
                total_traders = EXCLUDED.total_traders,
                unique_traders = EXCLUDED.unique_traders,
                whale_traders = EXCLUDED.whale_traders,
                profitable_traders = EXCLUDED.profitable_traders,
                losing_traders = EXCLUDED.losing_traders,
                avg_trader_pnl = EXCLUDED.avg_trader_pnl,
                median_trader_pnl = EXCLUDED.median_trader_pnl,
                stddev_trader_pnl = EXCLUDED.stddev_trader_pnl,
                max_trader_profit = EXCLUDED.max_trader_profit,
                max_trader_loss = EXCLUDED.max_trader_loss,
                total_volume = EXCLUDED.total_volume,
                whale_volume = EXCLUDED.whale_volume,
                whale_volume_pct = EXCLUDED.whale_volume_pct,
                retail_volume_pct = EXCLUDED.retail_volume_pct,
                resolution_date = EXCLUDED.resolution_date,
                resolution_quality_score = EXCLUDED.resolution_quality_score,
                was_disputed = EXCLUDED.was_disputed,
                dispute_duration_hours = EXCLUDED.dispute_duration_hours,
                manipulation_score = EXCLUDED.manipulation_score,
                price_manipulation_events = EXCLUDED.price_manipulation_events,
                sharpe_ratio = EXCLUDED.sharpe_ratio,
                profit_factor = EXCLUDED.profit_factor,
                win_rate_all_traders = EXCLUDED.win_rate_all_traders,
                updated_at = NOW()
        """)
        
        await self.session.execute(query, {
            "market_id": market_id,
            "total_traders": success.total_traders,
            "unique_traders": success.unique_traders,
            "whale_traders": whale_activity.whale_count,
            "profitable_traders": success.profitable_traders,
            "losing_traders": success.losing_traders,
            "avg_trader_pnl": float(success.avg_trader_pnl),
            "median_trader_pnl": float(success.median_trader_pnl),
            "stddev_trader_pnl": float(success.stddev_trader_pnl),
            "max_trader_profit": float(success.max_trader_profit) if success.max_trader_profit else None,
            "max_trader_loss": float(success.max_trader_loss) if success.max_trader_loss else None,
            "total_volume": float(success.total_volume),
            "whale_volume": float(whale_activity.whale_buy_volume + whale_activity.whale_sell_volume),
            "whale_volume_pct": whale_volume_pct,
            "retail_volume_pct": retail_volume_pct,
            "resolution_date": success.resolution_date,
            "resolution_quality_score": success.resolution_quality_score,
            "was_disputed": success.was_disputed,
            "dispute_duration_hours": success.dispute_duration_hours,
            "manipulation_score": success.manipulation_score,
            "price_manipulation_events": success.price_manipulation_events,
            "sharpe_ratio": success.sharpe_ratio,
            "profit_factor": success.profit_factor,
            "win_rate_all_traders": success.win_rate_all_traders
        })
        
        await self.session.commit()
        
        self.logger.info(
            "market_success_metrics_updated",
            market_id=market_id,
            sharpe_ratio=success.sharpe_ratio,
            win_rate=success.win_rate_all_traders
        )
    
    async def _get_resolution_info(self, market_id: str) -> Optional[Dict]:
        """Get resolution information for a market."""
        query = text("""
            SELECT 
                resolution_date,
                status,
                resolved_outcome_id
            FROM markets
            WHERE id = :market_id
        """)
        
        result = await self.session.execute(query, {"market_id": market_id})
        row = result.fetchone()
        
        if not row:
            return None
        
        return {
            "resolution_date": row.resolution_date,
            "was_disputed": False,  # TODO: Track disputes when API provides this data
            "status": row.status
        }
    
    async def _calculate_resolution_quality(self, market_id: str) -> float:
        """
        Calculate resolution quality score (0-1).
        
        For now, returns 1.0 (perfect) unless we detect issues.
        In future, this will incorporate:
        - Dispute history
        - Time to resolve
        - Community feedback
        """
        # TODO: Implement comprehensive quality scoring when dispute data is available
        return 1.0
