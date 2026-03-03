"""
Tier Performance Analyzer for Polymarket.

Analyzes historical performance by trader tier - not all markets favor all tiers.
Professional quant approach: Follow whales only where they have proven edge.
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
class TierStats:
    """Performance statistics for a trader tier."""
    
    tier: str  # 'whale', 'profitable', 'active', 'novice'
    avg_win_rate: float  # Average win rate for this tier
    avg_pnl: Decimal  # Average P&L per trader
    trader_count: int  # Number of traders in tier
    total_volume: Decimal  # Total volume traded
    avg_trades_per_trader: float  # Average trade count


@dataclass
class TierPerformanceAnalysis:
    """Complete tier performance analysis for a market/category."""
    
    market_id: Optional[str]
    category: Optional[str]
    tier_stats: Dict[str, TierStats]
    best_performing_tier: str
    whale_advantage: float  # Whale win rate - average win rate
    lookback_days: int


class TierPerformanceAnalyzer:
    """
    Analyzes historical performance by trader tier per market/category.
    
    Theory: Not all markets are equally profitable for all tiers.
    Politics markets might favor informed traders (whales/profitable),
    while sports markets might be more efficient (all tiers similar).
    
    Professional Insight:
    - Follow whales in markets where they have proven edge (>60% win rate)
    - Avoid markets where even whales struggle (<55% win rate)
    - Category-specific expertise matters (politics != sports != crypto)
    
    Use Cases:
    1. Market Selection: Skip markets where whales don't win
    2. Position Sizing: Increase size where whale edge is highest
    3. Strategy Validation: Is our edge from skill or whale-following?
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the tier performance analyzer.
        
        Args:
            session: Database session for querying trader data
        """
        self.session = session
        self.logger = logger
    
    async def analyze_tier_performance(
        self,
        market_id: Optional[str] = None,
        category: Optional[str] = None,
        lookback_days: int = 90
    ) -> TierPerformanceAnalysis:
        """
        Analyze performance by trader tier.
        
        Args:
            market_id: Specific market to analyze (optional)
            category: Market category to analyze (optional)
            lookback_days: Days of history to analyze
            
        Returns:
            TierPerformanceAnalysis with stats by tier
        """
        if market_id and category:
            self.logger.warning(
                "both_market_and_category_specified",
                message="Using market_id only, ignoring category"
            )
            category = None
        
        tier_stats = await self.get_tier_performance(
            market_id=market_id,
            category=category,
            lookback_days=lookback_days
        )
        
        if not tier_stats:
            self.logger.warning(
                "no_tier_performance_data",
                market_id=market_id,
                category=category
            )
            return TierPerformanceAnalysis(
                market_id=market_id,
                category=category,
                tier_stats={},
                best_performing_tier='unknown',
                whale_advantage=0.0,
                lookback_days=lookback_days
            )
        
        # Find best performing tier by win rate
        best_tier = max(tier_stats.items(), key=lambda x: x[1].avg_win_rate)[0]
        
        # Calculate whale advantage
        whale_win_rate = tier_stats.get('whale', TierStats('whale', 0.5, Decimal("0"), 0, Decimal("0"), 0)).avg_win_rate
        all_win_rates = [stats.avg_win_rate for stats in tier_stats.values()]
        avg_win_rate = sum(all_win_rates) / len(all_win_rates) if all_win_rates else 0.5
        whale_advantage = whale_win_rate - avg_win_rate
        
        self.logger.info(
            "tier_performance_analyzed",
            market_id=market_id,
            category=category,
            best_tier=best_tier,
            whale_advantage=f"{whale_advantage:.3f}",
            tier_count=len(tier_stats)
        )
        
        return TierPerformanceAnalysis(
            market_id=market_id,
            category=category,
            tier_stats=tier_stats,
            best_performing_tier=best_tier,
            whale_advantage=whale_advantage,
            lookback_days=lookback_days
        )
    
    async def get_tier_performance(
        self,
        market_id: Optional[str] = None,
        category: Optional[str] = None,
        lookback_days: int = 90
    ) -> Dict[str, TierStats]:
        """
        Get performance stats by trader tier.
        
        Args:
            market_id: Specific market (optional)
            category: Market category (optional)
            lookback_days: Days to look back
            
        Returns:
            Dict mapping tier name to TierStats
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        
        # Build query based on what's specified
        if market_id:
            # Market-specific performance
            query = text("""
                SELECT 
                    tp.trader_tier,
                    AVG(tp.win_rate) as avg_win_rate,
                    AVG(tp.total_pnl) as avg_pnl,
                    COUNT(DISTINCT tp.trader_id) as trader_count,
                    SUM(tma.total_volume) as total_volume,
                    AVG(tp.total_trades) as avg_trades
                FROM trader_profiles tp
                JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
                WHERE tma.market_id = :market_id
                  AND tp.api_last_updated > :cutoff_date
                  AND tp.total_trades >= 10
                GROUP BY tp.trader_tier
            """)
            params = {"market_id": market_id, "cutoff_date": cutoff_date, "category": None}
        
        elif category:
            # Category-specific performance
            query = text("""
                SELECT 
                    tp.trader_tier,
                    AVG(tp.win_rate) as avg_win_rate,
                    AVG(tp.total_pnl) as avg_pnl,
                    COUNT(DISTINCT tp.trader_id) as trader_count,
                    SUM(tma.total_volume) as total_volume,
                    AVG(tp.total_trades) as avg_trades
                FROM trader_profiles tp
                JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
                JOIN markets m ON tma.market_id = m.id
                WHERE m.category = :category
                  AND tp.api_last_updated > :cutoff_date
                  AND tp.total_trades >= 10
                GROUP BY tp.trader_tier
            """)
            params = {"market_id": None, "cutoff_date": cutoff_date, "category": category}
        
        else:
            # Global performance across all markets
            query = text("""
                SELECT 
                    tp.trader_tier,
                    AVG(tp.win_rate) as avg_win_rate,
                    AVG(tp.total_pnl) as avg_pnl,
                    COUNT(DISTINCT tp.trader_id) as trader_count,
                    SUM(tp.total_volume_traded) as total_volume,
                    AVG(tp.total_trades) as avg_trades
                FROM trader_profiles tp
                WHERE tp.api_last_updated > :cutoff_date
                  AND tp.total_trades >= 10
                GROUP BY tp.trader_tier
            """)
            params = {"market_id": None, "cutoff_date": cutoff_date, "category": None}
        
        result = await self.session.execute(query, params)
        rows = result.fetchall()
        
        return {
            row.trader_tier: TierStats(
                tier=row.trader_tier,
                avg_win_rate=float(row.avg_win_rate),
                avg_pnl=Decimal(str(row.avg_pnl)),
                trader_count=row.trader_count,
                total_volume=Decimal(str(row.total_volume)) if row.total_volume else Decimal("0"),
                avg_trades_per_trader=float(row.avg_trades)
            )
            for row in rows
        }
    
    async def get_tier_performance_factor(
        self,
        market_id: Optional[str] = None,
        category: Optional[str] = None,
        lookback_days: int = 90
    ) -> Optional[float]:
        """
        Get tier performance as a factor (0-1) for factor analysis.
        
        Returns whale win rate normalized to 0-1 scale.
        This is the main method used by FactorCalculator.
        
        Args:
            market_id: Market to analyze
            category: Category to analyze
            lookback_days: Days to look back
            
        Returns:
            Tier performance factor or None if insufficient data
        """
        try:
            tier_stats = await self.get_tier_performance(
                market_id=market_id,
                category=category,
                lookback_days=lookback_days
            )
            
            if 'whale' not in tier_stats:
                return None
            
            whale_stats = tier_stats['whale']
            
            # Need minimum sample size
            if whale_stats.trader_count < 3:
                return None
            
            # Return whale win rate as factor
            # 0.5 (50%) = 0.0, 1.0 (100%) = 1.0
            # Normalize: (win_rate - 0.5) * 2
            return max(0.0, (whale_stats.avg_win_rate - 0.5) * 2)
            
        except Exception as e:
            self.logger.error(
                "tier_performance_factor_failed",
                market_id=market_id,
                category=category,
                error=str(e)
            )
            return None
    
    async def should_trade_market(
        self,
        market_id: Optional[str] = None,
        category: Optional[str] = None,
        min_whale_win_rate: float = 0.55
    ) -> tuple[bool, str]:
        """
        Determine if a market should be traded based on tier performance.
        
        Professional risk management: Don't trade markets where even whales lose.
        
        Args:
            market_id: Market to check
            category: Category to check
            min_whale_win_rate: Minimum whale win rate threshold
            
        Returns:
            (should_trade, reason) tuple
        """
        analysis = await self.analyze_tier_performance(
            market_id=market_id,
            category=category
        )
        
        if 'whale' not in analysis.tier_stats:
            return False, "NO_WHALE_DATA"
        
        whale_stats = analysis.tier_stats['whale']
        
        if whale_stats.trader_count < 3:
            return False, f"INSUFFICIENT_WHALES: only {whale_stats.trader_count}"
        
        if whale_stats.avg_win_rate < min_whale_win_rate:
            return False, f"WHALES_STRUGGLING: {whale_stats.avg_win_rate:.1%} win rate"
        
        if whale_stats.avg_pnl < 0:
            return False, f"WHALES_LOSING_MONEY: ${whale_stats.avg_pnl:.2f} avg P&L"
        
        return True, f"WHALES_PROFITABLE: {whale_stats.avg_win_rate:.1%} win rate, ${whale_stats.avg_pnl:.2f} avg P&L"
    
    async def get_category_rankings(
        self,
        lookback_days: int = 90
    ) -> List[tuple[str, float]]:
        """
        Rank categories by whale performance.
        
        Professional approach: Focus capital on categories where whales excel.
        
        Args:
            lookback_days: Days to analyze
            
        Returns:
            List of (category, whale_win_rate) sorted by performance
        """
        query = text("""
            SELECT 
                m.category,
                AVG(tp.win_rate) as avg_whale_win_rate,
                COUNT(DISTINCT tp.trader_id) as whale_count
            FROM trader_profiles tp
            JOIN trader_market_activity tma ON tp.trader_id = tma.trader_id
            JOIN markets m ON tma.market_id = m.id
            WHERE tp.trader_tier = 'whale'
              AND tp.api_last_updated > NOW() - make_interval(days => :days)
              AND tp.total_trades >= 10
              AND m.category IS NOT NULL
            GROUP BY m.category
            HAVING COUNT(DISTINCT tp.trader_id) >= 3
            ORDER BY avg_whale_win_rate DESC
        """)
        
        result = await self.session.execute(query, {"days": lookback_days})
        rows = result.fetchall()
        
        return [
            (row.category, float(row.avg_whale_win_rate))
            for row in rows
        ]
    
    def interpret_tier_performance(
        self,
        analysis: TierPerformanceAnalysis
    ) -> dict:
        """
        Interpret tier performance with actionable recommendations.
        
        Professional quant guidance.
        
        Args:
            analysis: Tier performance analysis
            
        Returns:
            Dictionary with interpretation and recommendations
        """
        if not analysis.tier_stats:
            return {
                'interpretation': 'NO_DATA',
                'recommendation': 'SKIP_MARKET',
                'reasoning': 'Insufficient tier performance data'
            }
        
        whale_stats = analysis.tier_stats.get('whale')
        
        if not whale_stats or whale_stats.trader_count < 3:
            return {
                'interpretation': 'INSUFFICIENT_WHALE_DATA',
                'recommendation': 'SKIP_OR_REDUCE_SIZE',
                'reasoning': f"Only {whale_stats.trader_count if whale_stats else 0} whales"
            }
        
        if whale_stats.avg_win_rate >= 0.65:
            return {
                'interpretation': 'STRONG_WHALE_EDGE',
                'recommendation': 'INCREASE_POSITION_SIZE_BY_50%',
                'reasoning': f"Whales win {whale_stats.avg_win_rate:.1%}, advantage: {analysis.whale_advantage:.1%}",
                'confidence': 'HIGH'
            }
        
        elif whale_stats.avg_win_rate >= 0.55:
            return {
                'interpretation': 'MODERATE_WHALE_EDGE',
                'recommendation': 'NORMAL_POSITION_SIZING',
                'reasoning': f"Whales win {whale_stats.avg_win_rate:.1%}",
                'confidence': 'MODERATE'
            }
        
        else:
            return {
                'interpretation': 'WEAK_OR_NO_EDGE',
                'recommendation': 'SKIP_MARKET_OR_REDUCE_BY_75%',
                'reasoning': f"Even whales only win {whale_stats.avg_win_rate:.1%}",
                'confidence': 'LOW'
            }
