"""
Context Storage - Database persistence for MarketContext.

Provides:
- Async batch insert/update operations
- Point-in-time queries for backtesting
- Latest context retrieval
- Efficient caching integration
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, TYPE_CHECKING

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.analytics.context.models import (
    MarketContext,
    ContextCalculationTier,
)

if TYPE_CHECKING:
    from polytrader.data.storage import Database

logger = get_logger(__name__)


class ContextStorage:
    """
    Database storage layer for MarketContext.
    
    Handles all database operations for the market_context table:
    - Batch inserts for scheduled calculations
    - Point-in-time queries for backtesting
    - Latest context retrieval
    - Cache invalidation coordination
    """
    
    def __init__(self, database: "Database"):
        """
        Initialize ContextStorage.
        
        Args:
            database: Database instance for async operations
        """
        self.database = database
        self.logger = logger
    
    async def save_batch(
        self,
        contexts: List[MarketContext],
        session: Optional[AsyncSession] = None,
    ) -> int:
        """
        Save a batch of MarketContext objects to the database.
        
        Uses upsert semantics (ON CONFLICT DO UPDATE) for efficiency.
        
        Args:
            contexts: List of MarketContext objects to save
            session: Optional session (creates new if not provided)
            
        Returns:
            Number of records saved
        """
        if not contexts:
            return 0
        
        async def _save(sess: AsyncSession) -> int:
            insert_query = text("""
                INSERT INTO market_context (
                    market_id, outcome_id, calculated_at,
                    -- Factors
                    liquidity_factor, volume_factor, time_to_close_factor,
                    momentum_factor, volatility_factor,
                    category_politics, category_crypto, category_sports,
                    smart_money_factor, whale_activity_factor, market_profitability_factor,
                    quality_factor, manipulation_risk_factor,
                    flow_imbalance_factor, orderbook_pressure_factor,
                    steam_move_factor, reverse_line_factor,
                    sentiment_divergence_factor, crowding_risk_factor,
                    smart_money_momentum_factor, tier_performance_factor,
                    price_impact_asymmetry, effective_spread, toxicity_score,
                    liquidity_percentile, volume_percentile, momentum_percentile,
                    composite_factor_score,
                    -- Metrics
                    implied_probability, true_probability_estimate, edge, value_ratio,
                    mispricing_score, kelly_fraction, sharpe_ratio, sortino_ratio,
                    var_95, max_drawdown, information_ratio, price_discovery_speed,
                    calibration_accuracy, days_to_resolution, resolution_confidence,
                    -- Exploitability
                    exploitability_score, bias_score, dominant_bias,
                    cascade_active, cascade_direction, cascade_stage,
                    cascade_confidence, cascade_reversal_prob,
                    flb_score, recency_bias_score, herding_intensity, anchoring_score,
                    squeeze_risk, crowding_risk, smart_money_pct, retail_pct,
                    -- Composites
                    trade_quality_score, risk_adjusted_opportunity,
                    -- Metadata
                    calculation_version, calculation_tier, data_quality_flags
                ) VALUES (
                    :market_id, :outcome_id, :calculated_at,
                    :liquidity_factor, :volume_factor, :time_to_close_factor,
                    :momentum_factor, :volatility_factor,
                    :category_politics, :category_crypto, :category_sports,
                    :smart_money_factor, :whale_activity_factor, :market_profitability_factor,
                    :quality_factor, :manipulation_risk_factor,
                    :flow_imbalance_factor, :orderbook_pressure_factor,
                    :steam_move_factor, :reverse_line_factor,
                    :sentiment_divergence_factor, :crowding_risk_factor,
                    :smart_money_momentum_factor, :tier_performance_factor,
                    :price_impact_asymmetry, :effective_spread, :toxicity_score,
                    :liquidity_percentile, :volume_percentile, :momentum_percentile,
                    :composite_factor_score,
                    :implied_probability, :true_probability_estimate, :edge, :value_ratio,
                    :mispricing_score, :kelly_fraction, :sharpe_ratio, :sortino_ratio,
                    :var_95, :max_drawdown, :information_ratio, :price_discovery_speed,
                    :calibration_accuracy, :days_to_resolution, :resolution_confidence,
                    :exploitability_score, :bias_score, :dominant_bias,
                    :cascade_active, :cascade_direction, :cascade_stage,
                    :cascade_confidence, :cascade_reversal_prob,
                    :flb_score, :recency_bias_score, :herding_intensity, :anchoring_score,
                    :squeeze_risk, :crowding_risk, :smart_money_pct, :retail_pct,
                    :trade_quality_score, :risk_adjusted_opportunity,
                    :calculation_version, :calculation_tier, CAST(:data_quality_flags AS jsonb)
                )
                ON CONFLICT (market_id, outcome_id, calculated_at)
                DO UPDATE SET
                    liquidity_factor = EXCLUDED.liquidity_factor,
                    volume_factor = EXCLUDED.volume_factor,
                    momentum_factor = EXCLUDED.momentum_factor,
                    volatility_factor = EXCLUDED.volatility_factor,
                    smart_money_factor = EXCLUDED.smart_money_factor,
                    exploitability_score = EXCLUDED.exploitability_score,
                    bias_score = EXCLUDED.bias_score,
                    cascade_active = EXCLUDED.cascade_active,
                    cascade_stage = EXCLUDED.cascade_stage,
                    trade_quality_score = EXCLUDED.trade_quality_score,
                    edge = EXCLUDED.edge,
                    kelly_fraction = EXCLUDED.kelly_fraction
            """)
            
            count = 0
            for ctx in contexts:
                try:
                    params = self._context_to_params(ctx)
                    await sess.execute(insert_query, params)
                    count += 1
                except Exception as e:
                    self.logger.warning(
                        "context_save_failed",
                        market_id=ctx.market_id,
                        error=str(e),
                    )
            
            await sess.commit()
            return count
        
        if session:
            return await _save(session)
        else:
            async with self.database.async_session() as sess:
                return await _save(sess)
    
    async def get_latest(
        self,
        market_id: str,
        outcome_id: Optional[str] = None,
        session: Optional[AsyncSession] = None,
    ) -> Optional[MarketContext]:
        """
        Get the latest context for a market.
        
        Args:
            market_id: Market ID
            outcome_id: Optional outcome ID
            session: Optional session
            
        Returns:
            Latest MarketContext or None
        """
        async def _get(sess: AsyncSession) -> Optional[MarketContext]:
            if outcome_id:
                query = text("""
                    SELECT * FROM market_context
                    WHERE market_id = :market_id AND outcome_id = :outcome_id
                    ORDER BY calculated_at DESC
                    LIMIT 1
                """)
                result = await sess.execute(
                    query, {"market_id": market_id, "outcome_id": outcome_id}
                )
            else:
                query = text("""
                    SELECT * FROM market_context
                    WHERE market_id = :market_id AND outcome_id IS NULL
                    ORDER BY calculated_at DESC
                    LIMIT 1
                """)
                result = await sess.execute(query, {"market_id": market_id})
            
            row = result.fetchone()
            if row:
                return MarketContext.from_db_row(row)
            return None
        
        if session:
            return await _get(session)
        else:
            async with self.database.async_session() as sess:
                return await _get(sess)
    
    async def get_as_of(
        self,
        market_id: str,
        outcome_id: Optional[str],
        as_of: datetime,
        session: Optional[AsyncSession] = None,
    ) -> Optional[MarketContext]:
        """
        Get context as it was at a specific point in time (for backtesting).
        
        Args:
            market_id: Market ID
            outcome_id: Outcome ID (can be None)
            as_of: Point in time to query
            session: Optional session
            
        Returns:
            MarketContext as of the specified time, or None
        """
        async def _get(sess: AsyncSession) -> Optional[MarketContext]:
            query = text("""
                SELECT * FROM get_market_context_as_of(:market_id, :outcome_id, :as_of)
            """)
            result = await sess.execute(
                query,
                {"market_id": market_id, "outcome_id": outcome_id, "as_of": as_of}
            )
            row = result.fetchone()
            if row and row[0] is not None:  # Function returns NULL if no match
                return MarketContext.from_db_row(row)
            return None
        
        if session:
            return await _get(session)
        else:
            async with self.database.async_session() as sess:
                return await _get(sess)
    
    async def get_batch_latest(
        self,
        market_ids: List[str],
        session: Optional[AsyncSession] = None,
    ) -> Dict[str, MarketContext]:
        """
        Get latest context for multiple markets efficiently.
        
        Args:
            market_ids: List of market IDs
            session: Optional session
            
        Returns:
            Dict of market_id -> MarketContext
        """
        if not market_ids:
            return {}
        
        async def _get(sess: AsyncSession) -> Dict[str, MarketContext]:
            query = text("""
                SELECT DISTINCT ON (market_id) *
                FROM market_context
                WHERE market_id = ANY(:market_ids)
                ORDER BY market_id, calculated_at DESC
            """)
            result = await sess.execute(query, {"market_ids": market_ids})
            
            contexts = {}
            for row in result.fetchall():
                ctx = MarketContext.from_db_row(row)
                contexts[ctx.market_id] = ctx
            
            return contexts
        
        if session:
            return await _get(session)
        else:
            async with self.database.async_session() as sess:
                return await _get(sess)
    
    async def get_high_exploitability(
        self,
        min_score: float = 50.0,
        limit: int = 100,
        session: Optional[AsyncSession] = None,
    ) -> List[MarketContext]:
        """
        Get markets with high exploitability scores.
        
        Args:
            min_score: Minimum exploitability score
            limit: Maximum results
            session: Optional session
            
        Returns:
            List of MarketContext sorted by exploitability
        """
        async def _get(sess: AsyncSession) -> List[MarketContext]:
            query = text("""
                SELECT DISTINCT ON (market_id) *
                FROM market_context
                WHERE exploitability_score >= :min_score
                ORDER BY market_id, calculated_at DESC
            """)
            result = await sess.execute(query, {"min_score": min_score})
            
            contexts = [MarketContext.from_db_row(row) for row in result.fetchall()]
            # Sort by exploitability
            contexts.sort(key=lambda c: c.exploitability.exploitability_score, reverse=True)
            return contexts[:limit]
        
        if session:
            return await _get(session)
        else:
            async with self.database.async_session() as sess:
                return await _get(sess)
    
    async def get_active_cascades(
        self,
        limit: int = 50,
        session: Optional[AsyncSession] = None,
    ) -> List[MarketContext]:
        """
        Get markets with active information cascades.
        
        Args:
            limit: Maximum results
            session: Optional session
            
        Returns:
            List of MarketContext with active cascades
        """
        async def _get(sess: AsyncSession) -> List[MarketContext]:
            query = text("""
                SELECT DISTINCT ON (market_id) *
                FROM market_context
                WHERE cascade_active = TRUE
                ORDER BY market_id, calculated_at DESC
                LIMIT :limit
            """)
            result = await sess.execute(query, {"limit": limit})
            return [MarketContext.from_db_row(row) for row in result.fetchall()]
        
        if session:
            return await _get(session)
        else:
            async with self.database.async_session() as sess:
                return await _get(sess)
    
    async def cleanup_old_records(
        self,
        retention_days: int = 90,
        session: Optional[AsyncSession] = None,
    ) -> int:
        """
        Clean up old context records.
        
        Args:
            retention_days: Days to retain
            session: Optional session
            
        Returns:
            Number of records deleted
        """
        async def _cleanup(sess: AsyncSession) -> int:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
            query = text("""
                DELETE FROM market_context
                WHERE calculated_at < :cutoff
            """)
            result = await sess.execute(query, {"cutoff": cutoff})
            await sess.commit()
            return result.rowcount
        
        if session:
            return await _cleanup(session)
        else:
            async with self.database.async_session() as sess:
                return await _cleanup(sess)
    
    def _context_to_params(self, ctx: MarketContext) -> Dict:
        """Convert MarketContext to database parameters."""
        import json
        
        return {
            "market_id": ctx.market_id,
            "outcome_id": ctx.outcome_id,
            "calculated_at": ctx.calculated_at,
            # Factors
            "liquidity_factor": ctx.factors.liquidity_factor,
            "volume_factor": ctx.factors.volume_factor,
            "time_to_close_factor": ctx.factors.time_to_close_factor,
            "momentum_factor": ctx.factors.momentum_factor,
            "volatility_factor": ctx.factors.volatility_factor,
            "category_politics": ctx.factors.category_politics,
            "category_crypto": ctx.factors.category_crypto,
            "category_sports": ctx.factors.category_sports,
            "smart_money_factor": ctx.factors.smart_money_factor,
            "whale_activity_factor": ctx.factors.whale_activity_factor,
            "market_profitability_factor": ctx.factors.market_profitability_factor,
            "quality_factor": ctx.factors.quality_factor,
            "manipulation_risk_factor": ctx.factors.manipulation_risk_factor,
            "flow_imbalance_factor": ctx.factors.flow_imbalance_factor,
            "orderbook_pressure_factor": ctx.factors.orderbook_pressure_factor,
            "steam_move_factor": ctx.factors.steam_move_factor,
            "reverse_line_factor": ctx.factors.reverse_line_factor,
            "sentiment_divergence_factor": ctx.factors.sentiment_divergence_factor,
            "crowding_risk_factor": ctx.factors.crowding_risk_factor,
            "smart_money_momentum_factor": ctx.factors.smart_money_momentum_factor,
            "tier_performance_factor": ctx.factors.tier_performance_factor,
            "price_impact_asymmetry": ctx.factors.price_impact_asymmetry,
            "effective_spread": ctx.factors.effective_spread,
            "toxicity_score": ctx.factors.toxicity_score,
            "liquidity_percentile": ctx.factors.liquidity_percentile,
            "volume_percentile": ctx.factors.volume_percentile,
            "momentum_percentile": ctx.factors.momentum_percentile,
            "composite_factor_score": ctx.factors.composite_score,
            # Metrics
            "implied_probability": ctx.metrics.implied_probability,
            "true_probability_estimate": ctx.metrics.true_probability_estimate,
            "edge": ctx.metrics.edge,
            "value_ratio": ctx.metrics.value_ratio,
            "mispricing_score": ctx.metrics.mispricing_score,
            "kelly_fraction": ctx.metrics.kelly_fraction,
            "sharpe_ratio": ctx.metrics.sharpe_ratio,
            "sortino_ratio": ctx.metrics.sortino_ratio,
            "var_95": ctx.metrics.var_95,
            "max_drawdown": ctx.metrics.max_drawdown,
            "information_ratio": ctx.metrics.information_ratio,
            "price_discovery_speed": ctx.metrics.price_discovery_speed,
            "calibration_accuracy": ctx.metrics.calibration_accuracy,
            "days_to_resolution": ctx.metrics.days_to_resolution,
            "resolution_confidence": ctx.metrics.resolution_confidence,
            # Exploitability
            "exploitability_score": ctx.exploitability.exploitability_score,
            "bias_score": ctx.exploitability.bias_score,
            "dominant_bias": ctx.exploitability.biases.dominant_bias,
            "cascade_active": ctx.exploitability.cascade.active,
            "cascade_direction": ctx.exploitability.cascade.direction,
            "cascade_stage": ctx.exploitability.cascade.stage,
            "cascade_confidence": ctx.exploitability.cascade.confidence,
            "cascade_reversal_prob": ctx.exploitability.cascade.reversal_probability,
            "flb_score": ctx.exploitability.biases.flb_score,
            "recency_bias_score": ctx.exploitability.biases.recency_score,
            "herding_intensity": ctx.exploitability.biases.herding_intensity,
            "anchoring_score": ctx.exploitability.biases.anchoring_score,
            "squeeze_risk": ctx.exploitability.squeeze_risk,
            "crowding_risk": ctx.exploitability.crowding_risk,
            "smart_money_pct": ctx.exploitability.smart_money_pct,
            "retail_pct": ctx.exploitability.retail_pct,
            # Composites
            "trade_quality_score": ctx.trade_quality_score,
            "risk_adjusted_opportunity": ctx.risk_adjusted_opportunity,
            # Metadata
            "calculation_version": ctx.calculation_version,
            "calculation_tier": ctx.calculation_tier.value,
            "data_quality_flags": json.dumps(ctx.data_quality_flags),
        }
