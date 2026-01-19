"""
Performance Ranker Service.

Ranks traders by various performance metrics to create leaderboards:
- Total P&L
- Win Rate
- ROI (Return on Investment)
- Sharpe Ratio
- Consistency (lowest volatility)
- Volume (most active)

Calculates composite scores combining multiple dimensions.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class PerformanceRanker:
    """
    Service for ranking traders by performance metrics.
    
    Creates daily leaderboards across multiple dimensions and calculates
    composite performance scores.
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the performance ranker.
        
        Args:
            session: Database session
        """
        self.session = session
        self.logger = logger
    
    async def calculate_all_rankings(self, save_history: bool = True) -> Dict[str, int]:
        """
        Calculate rankings across all dimensions.
        
        Args:
            save_history: Whether to save performance history snapshot
        
        Returns:
            Dictionary with counts of traders ranked per dimension
        """
        results = {}
        
        # Calculate each ranking type
        results['total_pnl'] = await self.rank_by_total_pnl()
        results['win_rate'] = await self.rank_by_win_rate()
        results['roi'] = await self.rank_by_roi()
        results['sharpe'] = await self.rank_by_sharpe()
        results['consistency'] = await self.rank_by_consistency()
        results['volume'] = await self.rank_by_volume()
        
        # Calculate composite scores
        results['composite'] = await self.calculate_composite_scores()
        
        # Save historical snapshot
        if save_history:
            results['history_saved'] = await self.save_performance_history()
        
        self.logger.info(
            "rankings_calculated",
            **results
        )
        
        return results
    
    async def rank_by_total_pnl(self) -> int:
        """
        Rank traders by absolute profit.
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    total_pnl,
                    ROW_NUMBER() OVER (ORDER BY total_pnl DESC) as rank,
                    PERCENT_RANK() OVER (ORDER BY total_pnl DESC) * 100 as percentile
                FROM trader_profiles
                WHERE total_pnl > 0
                  AND total_trades >= 10
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'total_pnl',
                rank,
                total_pnl,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def rank_by_win_rate(self) -> int:
        """
        Rank traders by win rate.
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    win_rate,
                    ROW_NUMBER() OVER (ORDER BY win_rate DESC) as rank,
                    PERCENT_RANK() OVER (ORDER BY win_rate DESC) * 100 as percentile
                FROM trader_profiles
                WHERE win_rate IS NOT NULL
                  AND total_trades >= 20  -- Higher minimum for win rate
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'win_rate',
                rank,
                win_rate,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def rank_by_roi(self) -> int:
        """
        Rank traders by return on investment.
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    CASE 
                        WHEN total_volume_traded > 0 
                        THEN total_pnl / total_volume_traded 
                        ELSE 0 
                    END as roi,
                    ROW_NUMBER() OVER (
                        ORDER BY (total_pnl / NULLIF(total_volume_traded, 0)) DESC NULLS LAST
                    ) as rank,
                    PERCENT_RANK() OVER (
                        ORDER BY (total_pnl / NULLIF(total_volume_traded, 0)) DESC NULLS LAST
                    ) * 100 as percentile
                FROM trader_profiles
                WHERE total_trades >= 10
                  AND total_volume_traded > 1000
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'roi',
                rank,
                roi,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def rank_by_sharpe(self) -> int:
        """
        Rank traders by Sharpe ratio (risk-adjusted returns).
        
        Note: This requires historical position snapshots to calculate volatility.
        For now, we use a simplified version based on max_profit/max_loss ratio.
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    CASE 
                        WHEN max_loss < 0 AND max_profit > 0
                        THEN total_pnl / ABS(max_loss)  -- Simplified Sharpe-like metric
                        ELSE 0 
                    END as sharpe_proxy,
                    ROW_NUMBER() OVER (
                        ORDER BY (total_pnl / NULLIF(ABS(max_loss), 0)) DESC NULLS LAST
                    ) as rank,
                    PERCENT_RANK() OVER (
                        ORDER BY (total_pnl / NULLIF(ABS(max_loss), 0)) DESC NULLS LAST
                    ) * 100 as percentile
                FROM trader_profiles
                WHERE total_trades >= 20
                  AND max_loss < 0
                  AND max_profit > 0
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'sharpe',
                rank,
                sharpe_proxy,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def rank_by_consistency(self) -> int:
        """
        Rank traders by consistency (lowest P&L volatility).
        
        Consistency score = win_rate * (1 - volatility_proxy)
        where volatility_proxy = (max_profit - max_loss) / avg_position_size
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    win_rate * (1 - LEAST(
                        (max_profit - max_loss) / NULLIF(avg_position_size, 0),
                        1.0
                    )) as consistency_score,
                    ROW_NUMBER() OVER (
                        ORDER BY win_rate * (1 - LEAST(
                            (max_profit - max_loss) / NULLIF(avg_position_size, 0),
                            1.0
                        )) DESC NULLS LAST
                    ) as rank,
                    PERCENT_RANK() OVER (
                        ORDER BY win_rate * (1 - LEAST(
                            (max_profit - max_loss) / NULLIF(avg_position_size, 0),
                            1.0
                        )) DESC NULLS LAST
                    ) * 100 as percentile
                FROM trader_profiles
                WHERE total_trades >= 20
                  AND win_rate IS NOT NULL
                  AND avg_position_size > 0
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'consistency',
                rank,
                consistency_score,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def rank_by_volume(self) -> int:
        """
        Rank traders by total volume (most active).
        
        Returns:
            Number of traders ranked
        """
        query = text("""
            WITH ranked_traders AS (
                SELECT 
                    trader_id,
                    total_volume_traded,
                    ROW_NUMBER() OVER (ORDER BY total_volume_traded DESC) as rank,
                    PERCENT_RANK() OVER (ORDER BY total_volume_traded DESC) * 100 as percentile
                FROM trader_profiles
                WHERE total_volume_traded > 0
            )
            INSERT INTO trader_performance_rankings (
                trader_id, ranking_type, rank, score, percentile, calculated_date
            )
            SELECT 
                trader_id,
                'volume',
                rank,
                total_volume_traded,
                percentile,
                CURRENT_DATE
            FROM ranked_traders
            ON CONFLICT (trader_id, ranking_type, calculated_date) DO UPDATE
            SET rank = EXCLUDED.rank,
                score = EXCLUDED.score,
                percentile = EXCLUDED.percentile
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def calculate_composite_scores(self) -> int:
        """
        Calculate composite performance scores.
        
        Composite score = weighted average of percentile ranks:
        - P&L: 30%
        - Win Rate: 25%
        - ROI: 20%
        - Sharpe: 15%
        - Consistency: 10%
        
        Returns:
            Number of traders with composite scores calculated
        """
        query = text("""
            WITH latest_rankings AS (
                SELECT 
                    trader_id,
                    ranking_type,
                    percentile
                FROM trader_performance_rankings
                WHERE calculated_date = CURRENT_DATE
            ),
            pivoted AS (
                SELECT 
                    trader_id,
                    MAX(CASE WHEN ranking_type = 'total_pnl' THEN percentile END) as pnl_percentile,
                    MAX(CASE WHEN ranking_type = 'win_rate' THEN percentile END) as winrate_percentile,
                    MAX(CASE WHEN ranking_type = 'roi' THEN percentile END) as roi_percentile,
                    MAX(CASE WHEN ranking_type = 'sharpe' THEN percentile END) as sharpe_percentile,
                    MAX(CASE WHEN ranking_type = 'consistency' THEN percentile END) as consistency_percentile
                FROM latest_rankings
                GROUP BY trader_id
            )
            INSERT INTO trader_composite_scores (
                trader_id,
                composite_score,
                pnl_score,
                winrate_score,
                roi_score,
                sharpe_score,
                consistency_score,
                updated_at
            )
            SELECT 
                trader_id,
                COALESCE(pnl_percentile, 0) * 0.30 +
                COALESCE(winrate_percentile, 0) * 0.25 +
                COALESCE(roi_percentile, 0) * 0.20 +
                COALESCE(sharpe_percentile, 0) * 0.15 +
                COALESCE(consistency_percentile, 0) * 0.10 as composite,
                pnl_percentile,
                winrate_percentile,
                roi_percentile,
                sharpe_percentile,
                consistency_percentile,
                NOW()
            FROM pivoted
            ON CONFLICT (trader_id) DO UPDATE
            SET composite_score = EXCLUDED.composite_score,
                pnl_score = EXCLUDED.pnl_score,
                winrate_score = EXCLUDED.winrate_score,
                roi_score = EXCLUDED.roi_score,
                sharpe_score = EXCLUDED.sharpe_score,
                consistency_score = EXCLUDED.consistency_score,
                updated_at = NOW()
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        return result.rowcount
    
    async def save_performance_history(self) -> int:
        """
        Save daily snapshot of trader performance metrics.
        
        Works with existing trader_performance_history schema (simpler version).
        Call this after calculating all rankings.
        
        Returns:
            Number of trader history records saved
        """
        query = text("""
            INSERT INTO trader_performance_history (
                trader_id,
                snapshot_date,
                total_pnl,
                realized_pnl,
                win_rate,
                total_volume,
                position_count,
                sharpe_ratio,
                roi
            )
            SELECT 
                tp.trader_id,
                CURRENT_DATE,
                tp.total_pnl,
                tp.realized_pnl,
                tp.win_rate,
                tp.total_volume_traded,
                (SELECT COUNT(*) FROM trader_market_activity WHERE trader_id = tp.trader_id),
                CASE 
                    WHEN tp.max_loss < 0 AND tp.max_profit > 0
                    THEN tp.total_pnl / ABS(tp.max_loss)
                    ELSE NULL
                END as sharpe_ratio,
                CASE 
                    WHEN tp.total_volume_traded > 0 
                    THEN tp.total_pnl / tp.total_volume_traded 
                    ELSE 0 
                END as roi
            FROM trader_profiles tp
            WHERE tp.total_trades >= 10  -- Only save traders with meaningful history
            ON CONFLICT (trader_id, snapshot_date) DO UPDATE
            SET total_pnl = EXCLUDED.total_pnl,
                realized_pnl = EXCLUDED.realized_pnl,
                win_rate = EXCLUDED.win_rate,
                total_volume = EXCLUDED.total_volume,
                position_count = EXCLUDED.position_count,
                sharpe_ratio = EXCLUDED.sharpe_ratio,
                roi = EXCLUDED.roi
        """)
        
        result = await self.session.execute(query)
        await self.session.commit()
        
        self.logger.info(
            "performance_history_saved",
            records_saved=result.rowcount
        )
        
        return result.rowcount
    
    async def get_top_performers(
        self,
        limit: int = 100,
        min_trades: int = 20
    ) -> List[Dict]:
        """
        Get top performers by composite score.
        
        Args:
            limit: Maximum number of traders to return
            min_trades: Minimum number of trades required
            
        Returns:
            List of trader dictionaries with performance metrics
        """
        query = text("""
            SELECT 
                tp.trader_id,
                tp.total_pnl,
                tp.win_rate,
                tp.total_volume_traded,
                tp.total_trades,
                tp.trader_tier,
                tcs.composite_score,
                tcs.pnl_score,
                tcs.winrate_score,
                tcs.roi_score,
                tcs.sharpe_score,
                tcs.consistency_score
            FROM trader_profiles tp
            JOIN trader_composite_scores tcs ON tp.trader_id = tcs.trader_id
            WHERE tp.total_trades >= :min_trades
            ORDER BY tcs.composite_score DESC
            LIMIT :limit
        """)
        
        result = await self.session.execute(query, {
            "limit": limit,
            "min_trades": min_trades
        })
        
        return [dict(row._mapping) for row in result.fetchall()]
    
    async def get_leaderboard(
        self,
        ranking_type: str,
        limit: int = 100
    ) -> List[Dict]:
        """
        Get leaderboard for a specific ranking type.
        
        Args:
            ranking_type: Type of ranking ('total_pnl', 'win_rate', 'roi', etc.)
            limit: Maximum number of traders to return
            
        Returns:
            List of trader dictionaries with ranking info
        """
        query = text("""
            SELECT 
                tpr.trader_id,
                tpr.rank,
                tpr.score,
                tpr.percentile,
                tp.total_pnl,
                tp.win_rate,
                tp.total_trades,
                tp.trader_tier
            FROM trader_performance_rankings tpr
            JOIN trader_profiles tp ON tpr.trader_id = tp.trader_id
            WHERE tpr.ranking_type = :ranking_type
              AND tpr.calculated_date = CURRENT_DATE
            ORDER BY tpr.rank
            LIMIT :limit
        """)
        
        result = await self.session.execute(query, {
            "ranking_type": ranking_type,
            "limit": limit
        })
        
        return [dict(row._mapping) for row in result.fetchall()]
