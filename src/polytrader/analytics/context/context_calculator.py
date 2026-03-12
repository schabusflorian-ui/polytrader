"""
Context Calculator - Orchestrates all context calculations.

Combines:
- Factor calculation (from FactorCalculator)
- Metrics calculation (from market_metrics)
- Exploitability calculation (from ExploitabilityScorer/BiasQuantifier)

Into a unified MarketContext.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from polytrader.core.logging import get_logger
from polytrader.analytics.context.models import (
    MarketContext,
    ContextCalculationTier,
    FactorScores,
    CalculatedMetrics,
    ExploitabilityInfo,
    CascadeInfo,
    BiasInfo,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from polytrader.data.storage import Database
    from polytrader.core.models_polymarket import Market

logger = get_logger(__name__)


class ContextCalculator:
    """
    Orchestrates calculation of unified MarketContext.
    
    This class coordinates multiple calculation systems:
    1. FactorCalculator - for factor scores
    2. market_metrics queries - for calculated metrics
    3. ExploitabilityScorer/BiasQuantifier - for exploitability
    4. InformationCascadeDetector - for cascade detection
    
    It produces a unified MarketContext that can be:
    - Passed to strategies via StrategyContext
    - Stored in database for backtesting
    - Cached for low-latency access
    """
    
    def __init__(self, database: "Database"):
        """
        Initialize ContextCalculator.
        
        Args:
            database: Database instance
        """
        self.database = database
        self.logger = logger
        
        # Lazy-initialized components
        self._factor_calculator = None
        self._exploitability_scorer = None
        self._cascade_detector = None
        self._bias_quantifier = None
    
    async def calculate(
        self,
        market: "Market",
        outcome_id: Optional[str] = None,
        session: Optional["AsyncSession"] = None,
        tier: ContextCalculationTier = ContextCalculationTier.STANDARD,
    ) -> MarketContext:
        """
        Calculate full MarketContext for a market.
        
        Args:
            market: Market object
            outcome_id: Optional specific outcome
            session: Database session
            tier: Calculation tier (affects detail level)
            
        Returns:
            Complete MarketContext
        """
        market_id = market.id
        calculated_at = datetime.now(timezone.utc)
        
        data_quality_flags = {}
        
        # Calculate factors
        factors = await self._calculate_factors(market, outcome_id, session, data_quality_flags)
        
        # Calculate metrics
        metrics = await self._calculate_metrics(market_id, outcome_id, session, data_quality_flags)
        
        # Calculate exploitability (full calculation for tier 1 & 2)
        if tier in (ContextCalculationTier.HIGH_FREQ, ContextCalculationTier.STANDARD):
            exploitability = await self._calculate_exploitability(
                market_id, outcome_id, getattr(market, "category", None), session, data_quality_flags
            )
        else:
            # Simplified for tier 3
            exploitability = ExploitabilityInfo()
        
        # Calculate composite scores
        trade_quality_score = self._calculate_trade_quality(factors, metrics, exploitability)
        risk_adjusted_opportunity = self._calculate_risk_adjusted_opportunity(metrics, factors)
        
        return MarketContext(
            market_id=market_id,
            outcome_id=outcome_id,
            calculated_at=calculated_at,
            factors=factors,
            metrics=metrics,
            exploitability=exploitability,
            trade_quality_score=trade_quality_score,
            risk_adjusted_opportunity=risk_adjusted_opportunity,
            calculation_tier=tier,
            calculation_version="1.0.0",
            data_quality_flags=data_quality_flags,
        )
    
    # Default concurrency limit for parallel batch processing
    # Railway PostgreSQL: ~50 max connections, leave headroom for other services
    DEFAULT_BATCH_CONCURRENCY = 5

    async def calculate_batch(
        self,
        markets: List["Market"],
        tier: ContextCalculationTier = ContextCalculationTier.STANDARD,
        max_concurrency: Optional[int] = None,
    ) -> List[MarketContext]:
        """
        Calculate context for multiple markets with controlled parallelism.

        Uses a semaphore to limit concurrent database connections, preventing
        connection pool exhaustion while still achieving significant speedup
        over sequential processing.

        Args:
            markets: List of markets
            tier: Calculation tier
            max_concurrency: Maximum concurrent calculations (default: 5)
                Set based on database connection pool limits.

        Returns:
            List of MarketContext objects
        """
        if not markets:
            return []

        concurrency = max_concurrency or self.DEFAULT_BATCH_CONCURRENCY
        semaphore = asyncio.Semaphore(concurrency)
        failed_count = 0

        async def calculate_one(market: "Market", index: int) -> Optional[MarketContext]:
            """Calculate context for a single market with semaphore protection."""
            async with semaphore:
                try:
                    # Each task gets its own session to avoid contention
                    async with self.database.async_session() as session:
                        ctx = await self.calculate(market, session=session, tier=tier)

                        # Progress logging every 100 markets
                        if (index + 1) % 100 == 0:
                            self.logger.debug(
                                "batch_calculation_progress",
                                completed=index + 1,
                                total=len(markets),
                                tier=tier.name,
                            )

                        return ctx
                except Exception as e:
                    self.logger.warning(
                        "context_calculation_failed",
                        market_id=market.id,
                        error=str(e),
                    )
                    return None

        # Create all tasks
        tasks = [calculate_one(market, i) for i, market in enumerate(markets)]

        # Execute with controlled concurrency
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Collect successful results
        contexts = []
        for result in results:
            if isinstance(result, MarketContext):
                contexts.append(result)
            elif isinstance(result, Exception):
                failed_count += 1
                self.logger.warning(
                    "batch_task_exception",
                    error=str(result),
                )
            elif result is None:
                failed_count += 1

        self.logger.info(
            "batch_context_calculated",
            total=len(markets),
            successful=len(contexts),
            failed=failed_count,
            tier=tier.name,
            concurrency=concurrency,
        )

        return contexts
    
    async def _calculate_factors(
        self,
        market: "Market",
        outcome_id: Optional[str],
        session: Optional["AsyncSession"],
        data_quality_flags: Dict,
    ) -> FactorScores:
        """Calculate factor scores for a market."""
        try:
            from polytrader.analytics.factors.factor_calculator import FactorCalculator

            # Get outcome_id - use first outcome if not provided
            oid = outcome_id
            if not oid and hasattr(market, 'outcomes') and market.outcomes:
                oid = market.outcomes[0].id if hasattr(market.outcomes[0], 'id') else str(market.outcomes[0])

            # Fallback: generate a placeholder outcome_id if still None
            # This allows factor calculation to proceed with market-level factors
            if not oid:
                oid = f"{market.id}-primary"

            if session is None:
                async with self.database.async_session() as sess:
                    calculator = FactorCalculator(sess)
                    market_factors = await calculator.calculate_factors(market, outcome_id=oid)
            else:
                calculator = FactorCalculator(session)
                market_factors = await calculator.calculate_factors(market, outcome_id=oid)
            
            if market_factors is None:
                data_quality_flags["factors_missing"] = True
                return FactorScores()
            
            # Convert MarketFactors to FactorScores
            return FactorScores(
                liquidity_factor=market_factors.liquidity_factor,
                volume_factor=market_factors.volume_factor,
                time_to_close_factor=market_factors.time_to_close_factor,
                momentum_factor=market_factors.momentum_factor,
                volatility_factor=market_factors.volatility_factor,
                category_politics=market_factors.is_politics,
                category_crypto=market_factors.is_crypto,
                category_sports=market_factors.is_sports,
                smart_money_factor=market_factors.smart_money_factor,
                whale_activity_factor=market_factors.whale_activity_factor,
                market_profitability_factor=None,  # Removed: market_success_metrics empty
                quality_factor=None,  # Removed: constant 0.5 for unresolved markets
                manipulation_risk_factor=market_factors.manipulation_risk_factor,
                flow_imbalance_factor=market_factors.flow_imbalance_factor,
                orderbook_pressure_factor=market_factors.orderbook_pressure_factor,
                steam_move_factor=None,  # Removed: 9 queries/market, no strategy consumers
                reverse_line_factor=None,  # Removed: 8 queries/market, no strategy consumers
                sentiment_divergence_factor=market_factors.sentiment_divergence_factor,
                crowding_risk_factor=market_factors.crowding_risk_factor,
                smart_money_momentum_factor=market_factors.smart_money_momentum_factor,
                tier_performance_factor=market_factors.tier_performance_factor,
                price_impact_asymmetry=market_factors.price_impact_asymmetry,
                effective_spread=market_factors.effective_spread,
                toxicity_score=market_factors.toxicity_score,
                liquidity_percentile=market_factors.liquidity_percentile,
                volume_percentile=market_factors.volume_percentile,
                momentum_percentile=market_factors.momentum_percentile,
                composite_score=market_factors.composite_score,
            )
        except Exception as e:
            self.logger.warning("factor_calculation_failed", error=str(e))
            data_quality_flags["factors_error"] = str(e)
            return FactorScores()
    
    async def _calculate_metrics(
        self,
        market_id: str,
        outcome_id: Optional[str],
        session: Optional["AsyncSession"],
        data_quality_flags: Dict,
    ) -> CalculatedMetrics:
        """Fetch or calculate trading metrics."""
        try:
            from sqlalchemy import text
            
            query = text("""
                SELECT * FROM market_metrics
                WHERE market_id = :market_id
                  AND (outcome_id = :outcome_id OR (:outcome_id IS NULL AND outcome_id IS NULL))
                ORDER BY timestamp DESC
                LIMIT 1
            """)
            
            async def _fetch(sess):
                result = await sess.execute(
                    query, {"market_id": market_id, "outcome_id": outcome_id}
                )
                return result.fetchone()
            
            if session:
                row = await _fetch(session)
            else:
                async with self.database.async_session() as sess:
                    row = await _fetch(sess)
            
            if row is None:
                data_quality_flags["metrics_missing"] = True
                return CalculatedMetrics()
            
            # Convert row to dict
            row_dict = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
            
            return CalculatedMetrics(
                implied_probability=row_dict.get("implied_probability"),
                true_probability_estimate=row_dict.get("true_probability_estimate"),
                edge=row_dict.get("edge"),
                value_ratio=row_dict.get("value_ratio"),
                mispricing_score=row_dict.get("mispricing_score"),
                kelly_fraction=row_dict.get("kelly_fraction"),
                sharpe_ratio=row_dict.get("sharpe_ratio"),
                sortino_ratio=row_dict.get("sortino_ratio"),
                var_95=row_dict.get("var_95"),
                max_drawdown=row_dict.get("max_drawdown"),
                information_ratio=row_dict.get("information_ratio"),
                price_discovery_speed=row_dict.get("price_discovery_speed"),
                calibration_accuracy=row_dict.get("calibration_accuracy"),
                days_to_resolution=row_dict.get("days_to_resolution"),
                resolution_confidence=row_dict.get("resolution_confidence"),
            )
        except Exception as e:
            self.logger.warning("metrics_fetch_failed", error=str(e))
            data_quality_flags["metrics_error"] = str(e)
            return CalculatedMetrics()
    
    async def _calculate_exploitability(
        self,
        market_id: str,
        outcome_id: Optional[str],
        category: Optional[str],
        session: Optional["AsyncSession"],
        data_quality_flags: Dict,
    ) -> ExploitabilityInfo:
        """Calculate exploitability metrics."""
        try:
            exploitability = ExploitabilityInfo()
            
            async def _calc(sess):
                # Get bias metrics
                from polytrader.analytics.biases.bias_quantifier import BiasQuantifier
                from polytrader.analytics.biases.exploitability_scorer import ExploitabilityScorer
                from polytrader.analytics.biases.information_cascade import InformationCascadeDetector
                
                # Calculate bias metrics
                bias_quantifier = BiasQuantifier(sess)
                bias_metrics = await bias_quantifier.get_bias_metrics(market_id, category)
                
                if bias_metrics:
                    exploitability.biases = BiasInfo(
                        flb_score=bias_metrics.favorite_longshot_bias,
                        recency_score=bias_metrics.recency_bias,
                        herding_intensity=bias_metrics.herding_intensity,
                        anchoring_score=bias_metrics.anchoring_bias,
                    )
                    
                    # Determine dominant bias
                    bias_scores = {
                        "flb": abs(bias_metrics.favorite_longshot_bias),
                        "recency": bias_metrics.recency_bias,
                        "herding": bias_metrics.herding_intensity,
                        "anchoring": bias_metrics.anchoring_bias,
                    }
                    if max(bias_scores.values()) > 0.1:
                        exploitability.biases.dominant_bias = max(bias_scores, key=bias_scores.get)
                    
                    # Combined bias score
                    exploitability.bias_score = sum(bias_scores.values()) / 4
                
                # Calculate exploitability score - pass pre-computed bias metrics
                # to avoid duplicate BiasQuantifier.get_bias_metrics() call
                scorer = ExploitabilityScorer(sess)
                score = await scorer.score_market(
                    market_id, category, pre_computed_bias_metrics=bias_metrics
                )
                
                if score:
                    exploitability.exploitability_score = score.total_score
                    exploitability.squeeze_risk = score.squeeze_risk
                    exploitability.crowding_risk = score.crowding_risk
                    exploitability.smart_money_pct = score.smart_money_pct
                    exploitability.retail_pct = score.retail_pct
                    exploitability.recommended_strategies = score.recommended_strategies
                
                # Check for cascade
                if outcome_id:
                    cascade_detector = InformationCascadeDetector(sess)
                    cascade = await cascade_detector.detect_cascade(market_id, outcome_id)
                    
                    if cascade:
                        exploitability.cascade = CascadeInfo(
                            active=True,
                            direction=cascade.cascade_direction,
                            stage=cascade.stage,
                            confidence=cascade.confidence,
                            reversal_probability=cascade.reversal_probability,
                        )
                
                return exploitability
            
            if session:
                return await _calc(session)
            else:
                async with self.database.async_session() as sess:
                    return await _calc(sess)
                    
        except Exception as e:
            self.logger.warning("exploitability_calculation_failed", error=str(e))
            data_quality_flags["exploitability_error"] = str(e)
            return ExploitabilityInfo()
    
    def _calculate_trade_quality(
        self,
        factors: FactorScores,
        metrics: CalculatedMetrics,
        exploitability: ExploitabilityInfo,
    ) -> Optional[float]:
        """
        Calculate overall trade quality score (0-100).
        
        Combines:
        - Factor quality (liquidity, smart money)
        - Edge/value metrics
        - Exploitability
        """
        scores = []
        weights = []
        
        # Liquidity component (0-100)
        if factors.liquidity_percentile is not None:
            scores.append(factors.liquidity_percentile)
            weights.append(0.2)
        
        # Factor composite (0-100)
        if factors.composite_score is not None:
            scores.append(factors.composite_score)
            weights.append(0.2)
        
        # Edge component (scaled to 0-100)
        if metrics.edge is not None:
            edge_score = min(100, max(0, metrics.edge * 1000))  # 10% edge = 100
            scores.append(edge_score)
            weights.append(0.25)
        
        # Mispricing score (0-100)
        if metrics.mispricing_score is not None:
            scores.append(metrics.mispricing_score)
            weights.append(0.15)
        
        # Exploitability (0-100)
        if exploitability.exploitability_score > 0:
            scores.append(exploitability.exploitability_score)
            weights.append(0.2)
        
        if not scores:
            return None
        
        # Weighted average
        total_weight = sum(weights)
        weighted_sum = sum(s * w for s, w in zip(scores, weights))
        
        return weighted_sum / total_weight if total_weight > 0 else None
    
    def _calculate_risk_adjusted_opportunity(
        self,
        metrics: CalculatedMetrics,
        factors: FactorScores,
    ) -> Optional[float]:
        """Calculate risk-adjusted opportunity score."""
        if metrics.edge is None:
            return None
        
        # Use volatility or default
        vol = factors.volatility_factor if factors.volatility_factor else 0.3
        
        # Simple risk adjustment: edge / volatility
        if vol > 0:
            return metrics.edge / vol
        
        return metrics.edge
