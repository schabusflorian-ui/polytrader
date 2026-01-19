"""
Factor Outcome Validator for Polymarket.

Validates that whale factors actually predict market outcomes.
Professional quant approach: Measure Information Coefficient (IC).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional

import numpy as np
from scipy import stats
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import MarketFactors
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class FactorValidation:
    """Validation results for a factor."""
    
    factor_name: str
    ic: float  # Information Coefficient (Spearman correlation)
    p_value: float  # Statistical significance
    win_rate: float  # Win rate when factor > median
    predictions: int  # Sample size
    quality: str  # 'EXCEPTIONAL', 'STRONG', 'SIGNIFICANT', 'MARGINAL', 'WEAK'


@dataclass
class PredictionRecord:
    """Stored prediction for later validation."""
    
    market_id: str
    outcome_id: str
    predicted_at: datetime
    factors: MarketFactors
    predicted_outcome: str
    confidence: float


class FactorOutcomeValidator:
    """
    Validates that whale factors actually predict outcomes.
    
    Professional Insight from Quantitative Research:
    - Information Coefficient (IC) measures factor predictiveness
    - IC > 0.05 = statistically significant (p < 0.05)
    - IC > 0.10 = strong factor (Renaissance Medallion-level)
    - IC > 0.15 = exceptional factor (top 1% of all factors)
    
    Method (from AQR, Two Sigma, D.E. Shaw):
    1. Store factor values at time of prediction
    2. Wait for market resolution  
    3. Calculate Spearman rank correlation between factor values and outcomes
    4. Track IC over time to detect factor decay
    
    Why Spearman Correlation?
    - Robust to outliers
    - Captures monotonic (not just linear) relationships
    - Industry standard for factor validation
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize the factor outcome validator.
        
        Args:
            session: Database session for storing/retrieving predictions
        """
        self.session = session
        self.logger = logger
    
    async def record_factor_prediction(
        self,
        market_id: str,
        outcome_id: str,
        factors: MarketFactors,
        predicted_outcome: str,
        confidence: float,
        trade_id: Optional[str] = None
    ) -> int:
        """
        Store factor values at prediction time for later validation.
        
        Professional Practice: Always record what you predicted and why.
        
        Args:
            market_id: Market being predicted
            outcome_id: Outcome being predicted
            factors: All factor values at prediction time
            predicted_outcome: 'YES' or 'NO' or outcome_id
            confidence: 0-1 confidence in prediction
            trade_id: Optional link to actual trade
            
        Returns:
            prediction_id for tracking
        """
        try:
            query = text("""
                INSERT INTO factor_predictions (
                    market_id,
                    outcome_id,
                    predicted_at,
                    smart_money_factor,
                    sentiment_divergence_factor,
                    crowding_risk_factor,
                    smart_money_momentum_factor,
                    tier_performance_factor,
                    liquidity_factor,
                    volume_factor,
                    momentum_factor,
                    volatility_factor,
                    predicted_outcome,
                    confidence,
                    trade_id
                ) VALUES (
                    :market_id,
                    :outcome_id,
                    NOW(),
                    :smart_money,
                    :sentiment_div,
                    :crowding,
                    :smart_momentum,
                    :tier_perf,
                    :liquidity,
                    :volume,
                    :momentum,
                    :volatility,
                    :predicted_outcome,
                    :confidence,
                    :trade_id
                ) RETURNING id
            """)
            
            result = await self.session.execute(query, {
                "market_id": market_id,
                "outcome_id": outcome_id,
                "smart_money": factors.smart_money_factor,
                "sentiment_div": factors.sentiment_divergence_factor,
                "crowding": factors.crowding_risk_factor,
                "smart_momentum": factors.smart_money_momentum_factor,
                "tier_perf": factors.tier_performance_factor,
                "liquidity": factors.liquidity_factor,
                "volume": factors.volume_factor,
                "momentum": factors.momentum_factor,
                "volatility": factors.volatility_factor,
                "predicted_outcome": predicted_outcome,
                "confidence": confidence,
                "trade_id": trade_id
            })
            
            prediction_id = result.scalar()
            
            self.logger.info(
                "factor_prediction_recorded",
                prediction_id=prediction_id,
                market_id=market_id,
                confidence=confidence
            )
            
            return prediction_id
            
        except Exception as e:
            self.logger.error(
                "prediction_recording_failed",
                market_id=market_id,
                error=str(e)
            )
            raise
    
    async def validate_on_resolution(
        self,
        market_id: str,
        resolved_outcome_id: str,
        resolution_date: datetime,
        actual_pnl: Optional[Decimal] = None
    ) -> int:
        """
        Update predictions when market resolves and calculate accuracy.
        
        Professional Practice: Close the loop - validate predictions.
        
        Args:
            market_id: Market that resolved
            resolved_outcome_id: Which outcome won
            resolution_date: When it resolved
            actual_pnl: P&L if we traded this (optional)
            
        Returns:
            Number of predictions updated
        """
        try:
            # Update all predictions for this market
            query = text("""
                UPDATE factor_predictions
                SET 
                    actual_outcome = :actual_outcome,
                    resolved_at = :resolved_at,
                    correct = (predicted_outcome = :actual_outcome),
                    pnl = :pnl
                WHERE market_id = :market_id
                  AND resolved_at IS NULL
                RETURNING id
            """)
            
            result = await self.session.execute(query, {
                "market_id": market_id,
                "actual_outcome": resolved_outcome_id,
                "resolved_at": resolution_date,
                "pnl": actual_pnl
            })
            
            updated_count = len(result.fetchall())
            
            if updated_count > 0:
                self.logger.info(
                    "predictions_updated_on_resolution",
                    market_id=market_id,
                    updated_count=updated_count,
                    actual_outcome=resolved_outcome_id
                )
                
                # Trigger IC recalculation
                await self.update_all_factor_performance()
            
            return updated_count
            
        except Exception as e:
            self.logger.error(
                "validation_on_resolution_failed",
                market_id=market_id,
                error=str(e)
            )
            return 0
    
    async def get_factor_ic(
        self,
        factor_name: str,
        lookback_days: int = 90
    ) -> Optional[FactorValidation]:
        """
        Calculate Information Coefficient for a factor.
        
        Professional Method (from Quantitative Equity Portfolio Management):
        IC = Spearman rank correlation between factor values and forward returns
        
        Args:
            factor_name: Which factor to validate
            lookback_days: Days of history to analyze
            
        Returns:
            FactorValidation with IC and metrics
        """
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=lookback_days)
            
            # Get resolved predictions with factor values and outcomes
            query = text(f"""
                SELECT 
                    {factor_name},
                    CASE WHEN correct THEN 1.0 ELSE 0.0 END as outcome,
                    correct
                FROM factor_predictions
                WHERE resolved_at >= :cutoff_date
                  AND resolved_at IS NOT NULL
                  AND {factor_name} IS NOT NULL
                ORDER BY predicted_at
            """)
            
            result = await self.session.execute(query, {"cutoff_date": cutoff_date})
            rows = result.fetchall()
            
            if len(rows) < 10:  # Minimum sample size
                self.logger.warning(
                    "insufficient_predictions_for_ic",
                    factor=factor_name,
                    count=len(rows),
                    minimum=10
                )
                return None
            
            # Extract factor values and outcomes
            factor_values = [float(row[0]) for row in rows]
            outcomes = [float(row[1]) for row in rows]
            
            # Calculate Spearman rank correlation (IC)
            ic, p_value = stats.spearmanr(factor_values, outcomes)
            
            # Calculate win rate when factor > median
            median_factor = np.median(factor_values)
            high_factor_outcomes = [
                outcome for factor, outcome in zip(factor_values, outcomes)
                if factor > median_factor
            ]
            win_rate = np.mean(high_factor_outcomes) if high_factor_outcomes else 0.5
            
            # Classify factor quality
            if ic >= 0.15:
                quality = 'EXCEPTIONAL'
            elif ic >= 0.10:
                quality = 'STRONG'
            elif ic >= 0.05:
                quality = 'SIGNIFICANT'
            elif ic >= 0.03:
                quality = 'MARGINAL'
            else:
                quality = 'WEAK'
            
            self.logger.info(
                "factor_ic_calculated",
                factor=factor_name,
                ic=f"{ic:.4f}",
                p_value=f"{p_value:.4f}",
                quality=quality,
                sample_size=len(rows)
            )
            
            return FactorValidation(
                factor_name=factor_name,
                ic=ic,
                p_value=p_value,
                win_rate=win_rate,
                predictions=len(rows),
                quality=quality
            )
            
        except Exception as e:
            self.logger.error(
                "ic_calculation_failed",
                factor=factor_name,
                error=str(e)
            )
            return None
    
    async def update_all_factor_performance(self) -> Dict[str, FactorValidation]:
        """
        Update IC for all factors across multiple time horizons.
        
        Professional Practice: Track factor performance over time to detect decay.
        
        Returns:
            Dictionary mapping factor_name to FactorValidation
        """
        factors = [
            'smart_money_factor',
            'sentiment_divergence_factor',
            'crowding_risk_factor',
            'smart_money_momentum_factor',
            'tier_performance_factor',
            'liquidity_factor',
            'volume_factor',
            'momentum_factor',
            'volatility_factor'
        ]
        
        results = {}
        
        for factor_name in factors:
            try:
                # Calculate IC for multiple horizons
                ic_30d = await self.get_factor_ic(factor_name, lookback_days=30)
                ic_90d = await self.get_factor_ic(factor_name, lookback_days=90)
                ic_365d = await self.get_factor_ic(factor_name, lookback_days=365)
                
                # Store in database
                query = text("""
                    UPDATE factor_performance
                    SET 
                        ic_30d = :ic_30d,
                        ic_90d = :ic_90d,
                        ic_365d = :ic_365d,
                        win_rate_30d = :win_rate_30d,
                        win_rate_90d = :win_rate_90d,
                        predictions_30d = :pred_30d,
                        predictions_90d = :pred_90d,
                        p_value_30d = :p_30d,
                        p_value_90d = :p_90d,
                        last_calculated = NOW(),
                        updated_at = NOW()
                    WHERE factor_name = :factor_name
                """)
                
                await self.session.execute(query, {
                    "factor_name": factor_name,
                    "ic_30d": ic_30d.ic if ic_30d else None,
                    "ic_90d": ic_90d.ic if ic_90d else None,
                    "ic_365d": ic_365d.ic if ic_365d else None,
                    "win_rate_30d": ic_30d.win_rate if ic_30d else None,
                    "win_rate_90d": ic_90d.win_rate if ic_90d else None,
                    "pred_30d": ic_30d.predictions if ic_30d else 0,
                    "pred_90d": ic_90d.predictions if ic_90d else 0,
                    "p_30d": ic_30d.p_value if ic_30d else None,
                    "p_90d": ic_90d.p_value if ic_90d else None
                })
                
                if ic_90d:  # Use 90-day as primary
                    results[factor_name] = ic_90d
                    
            except Exception as e:
                self.logger.error(
                    "factor_performance_update_failed",
                    factor=factor_name,
                    error=str(e)
                )
        
        self.logger.info(
            "all_factor_performance_updated",
            factors_updated=len(results)
        )
        
        return results
    
    async def get_factor_performance_summary(self) -> List[Dict]:
        """
        Get summary of all factor performance metrics.
        
        Returns:
            List of factor performance dictionaries
        """
        query = text("""
            SELECT 
                factor_name,
                ic_30d,
                ic_90d,
                win_rate_30d,
                win_rate_90d,
                predictions_30d,
                predictions_90d,
                p_value_30d,
                p_value_90d,
                CASE 
                    WHEN ic_90d >= 0.15 THEN 'EXCEPTIONAL'
                    WHEN ic_90d >= 0.10 THEN 'STRONG'
                    WHEN ic_90d >= 0.05 THEN 'SIGNIFICANT'
                    WHEN ic_90d >= 0.03 THEN 'MARGINAL'
                    ELSE 'WEAK'
                END as quality_90d,
                last_calculated
            FROM factor_performance
            WHERE predictions_90d >= 10
            ORDER BY ic_90d DESC NULLS LAST
        """)
        
        result = await self.session.execute(query)
        rows = result.fetchall()
        
        return [
            {
                'factor_name': row.factor_name,
                'ic_30d': float(row.ic_30d) if row.ic_30d else None,
                'ic_90d': float(row.ic_90d) if row.ic_90d else None,
                'win_rate_30d': float(row.win_rate_30d) if row.win_rate_30d else None,
                'win_rate_90d': float(row.win_rate_90d) if row.win_rate_90d else None,
                'predictions_30d': row.predictions_30d,
                'predictions_90d': row.predictions_90d,
                'p_value_90d': float(row.p_value_90d) if row.p_value_90d else None,
                'quality_90d': row.quality_90d,
                'last_calculated': row.last_calculated
            }
            for row in rows
        ]
    
    async def check_factor_health(self) -> Dict[str, str]:
        """
        Check if factors meet deployment thresholds.
        
        Professional Thresholds:
        - IC >= 0.05 and p < 0.05 = PASS
        - IC = 0.03-0.05 = WATCH
        - IC < 0.03 = FAIL
        
        Returns:
            Dictionary mapping factor_name to status
        """
        summary = await self.get_factor_performance_summary()
        
        health = {}
        for factor in summary:
            ic = factor['ic_90d']
            p_value = factor['p_value_90d']
            
            if ic is None or p_value is None:
                health[factor['factor_name']] = 'INSUFFICIENT_DATA'
            elif ic >= 0.05 and p_value < 0.05:
                health[factor['factor_name']] = 'PASS'
            elif ic >= 0.03:
                health[factor['factor_name']] = 'WATCH'
            else:
                health[factor['factor_name']] = 'FAIL'
        
        return health
