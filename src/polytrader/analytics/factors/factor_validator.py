"""
Factor Validator - Out-of-sample validation to prevent overfitting.

Implements walk-forward validation and cross-validation for factor ICs.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OutcomeModel

logger = get_logger(__name__)


class FactorValidator:
    """
    Out-of-sample validation to prevent overfitting.
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize factor validator.
        
        Args:
            session: Database session
        """
        self.session = session
        
        logger.info("factor_validator_initialized")
    
    async def walk_forward_validation(
        self,
        train_months: int = 12,
        test_months: int = 3,
        min_markets: int = 50
    ) -> Dict[str, Dict[str, float]]:
        """
        Walk-forward validation:
        1. Train on 12 months of data
        2. Test on next 3 months
        3. Roll forward, repeat
        
        Args:
            train_months: Training window size in months
            test_months: Test window size in months
            min_markets: Minimum markets required per window
        
        Returns:
            Dictionary of train/test ICs by period
        """
        logger.info(
            "walk_forward_validation_started",
            train_months=train_months,
            test_months=test_months
        )
        
        # Get all resolved markets sorted by date
        result = await self.session.execute(
            select(MarketModel).where(
                MarketModel.resolved_outcome_id.isnot(None)
            ).order_by(MarketModel.resolution_date)
        )
        all_markets = result.scalars().all()
        
        if len(all_markets) < min_markets:
            logger.warning(
                "insufficient_markets_for_validation",
                available=len(all_markets),
                required=min_markets
            )
            return {}
        
        # Determine date range
        first_date = min(m.resolution_date for m in all_markets if m.resolution_date)
        last_date = max(m.resolution_date for m in all_markets if m.resolution_date)
        
        # Create validation periods
        periods = []
        current_train_start = first_date
        
        while current_train_start < last_date:
            train_end = current_train_start + timedelta(days=train_months * 30)
            test_start = train_end
            test_end = test_start + timedelta(days=test_months * 30)
            
            if test_end > last_date:
                break
            
            # Get markets in train/test windows
            train_markets = [
                m for m in all_markets 
                if m.resolution_date and current_train_start <= m.resolution_date < train_end
            ]
            test_markets = [
                m for m in all_markets
                if m.resolution_date and test_start <= m.resolution_date < test_end
            ]
            
            if len(train_markets) >= min_markets and len(test_markets) >= min_markets // 3:
                periods.append({
                    'train_start': current_train_start,
                    'train_end': train_end,
                    'test_start': test_start,
                    'test_end': test_end,
                    'train_markets': train_markets,
                    'test_markets': test_markets
                })
            
            # Roll forward by test_months
            current_train_start = test_start
        
        logger.info("validation_periods_created", periods=len(periods))
        
        # Calculate ICs for each period
        results = {}
        for i, period in enumerate(periods):
            logger.info(
                "processing_period",
                period=i+1,
                train_size=len(period['train_markets']),
                test_size=len(period['test_markets'])
            )
            
            # Calculate train ICs
            train_ics = await self._calculate_ics_for_markets(period['train_markets'])
            
            # Calculate test ICs
            test_ics = await self._calculate_ics_for_markets(period['test_markets'])
            
            period_key = f"period_{i+1}"
            results[period_key] = {
                'train_ics': train_ics,
                'test_ics': test_ics,
                'train_size': len(period['train_markets']),
                'test_size': len(period['test_markets']),
                'train_start': period['train_start'].isoformat(),
                'test_start': period['test_start'].isoformat()
            }
        
        # Calculate average degradation
        degradation = self._calculate_ic_degradation(results)
        
        logger.info(
            "walk_forward_validation_completed",
            periods=len(results),
            avg_degradation=degradation
        )
        
        return results
    
    async def _calculate_ics_for_markets(
        self,
        markets: List[MarketModel]
    ) -> Dict[str, float]:
        """
        Calculate ICs for a set of markets.
        
        Args:
            markets: List of markets
        
        Returns:
            Dictionary of factor ICs
        """
        if len(markets) < 10:
            return {}
        
        factor_values = {'momentum': [], 'liquidity': [], 'volume': []}
        outcomes = []
        
        for market in markets:
            # Get winning outcome
            outcome_result = await self.session.execute(
                select(OutcomeModel).where(
                    OutcomeModel.id == market.resolved_outcome_id
                )
            )
            winning_outcome = outcome_result.scalar_one_or_none()
            
            if not winning_outcome:
                continue
            
            # Simplified outcome value
            outcome_value = 1.0 if 'yes' in winning_outcome.name.lower() else 0.0
            outcomes.append(outcome_value)
            
            # Use market attributes as proxy factors
            factor_values['momentum'].append(float(market.volume_24h or 0))
            factor_values['liquidity'].append(float(market.liquidity or 0))
            factor_values['volume'].append(float(market.volume_total or 0))
        
        if len(outcomes) < 10:
            return {}
        
        # Calculate Spearman correlation
        ics = {}
        for factor_name, values in factor_values.items():
            ic = self._calculate_spearman(values, outcomes)
            ics[factor_name] = ic
        
        return ics
    
    def _calculate_spearman(self, x: List[float], y: List[float]) -> float:
        """
        Calculate Spearman rank correlation.
        
        Args:
            x: Factor values
            y: Outcome values
        
        Returns:
            Spearman correlation coefficient
        """
        if len(x) != len(y) or len(x) < 3:
            return 0.0
        
        n = len(x)
        
        # Rank the data
        def rank(data):
            sorted_data = sorted(enumerate(data), key=lambda item: item[1])
            ranks = [0] * len(data)
            for rank_val, (original_idx, _) in enumerate(sorted_data, 1):
                ranks[original_idx] = rank_val
            return ranks
        
        ranks_x = rank(x)
        ranks_y = rank(y)
        
        # Calculate Spearman correlation
        d_squared = sum((rx - ry) ** 2 for rx, ry in zip(ranks_x, ranks_y))
        
        rho = 1 - (6 * d_squared) / (n * (n**2 - 1))
        
        return rho
    
    def _calculate_ic_degradation(
        self,
        results: Dict[str, Dict]
    ) -> Dict[str, float]:
        """
        Calculate average IC degradation from train to test.
        
        Args:
            results: Walk-forward validation results
        
        Returns:
            Dictionary of average degradation by factor
        """
        degradation = {'momentum': [], 'liquidity': [], 'volume': []}
        
        for period_results in results.values():
            train_ics = period_results.get('train_ics', {})
            test_ics = period_results.get('test_ics', {})
            
            for factor in degradation:
                if factor in train_ics and factor in test_ics:
                    train_ic = train_ics[factor]
                    test_ic = test_ics[factor]
                    
                    if train_ic != 0:
                        deg = (test_ic - train_ic) / abs(train_ic)
                        degradation[factor].append(deg)
        
        # Calculate average degradation
        avg_degradation = {}
        for factor, values in degradation.items():
            if values:
                avg_degradation[factor] = sum(values) / len(values)
            else:
                avg_degradation[factor] = 0.0
        
        return avg_degradation
    
    def is_overfitted(
        self,
        validation_results: Dict[str, Dict],
        degradation_threshold: float = 0.30
    ) -> Tuple[bool, str]:
        """
        Determine if factors are overfitted based on validation results.
        
        Args:
            validation_results: Walk-forward validation results
            degradation_threshold: Maximum acceptable IC degradation (0.30 = 30%)
        
        Returns:
            (is_overfitted, reason) tuple
        """
        degradation = self._calculate_ic_degradation(validation_results)
        
        # Check if any factor has excessive degradation
        for factor, deg in degradation.items():
            if abs(deg) > degradation_threshold:
                reason = f"{factor} IC degrades {deg*100:.1f}% out-of-sample (threshold {degradation_threshold*100:.0f}%)"
                logger.warning("overfitting_detected", factor=factor, degradation=deg)
                return (True, reason)
        
        reason = f"All factors stable out-of-sample (max degradation {max(abs(d) for d in degradation.values())*100:.1f}%)"
        logger.info("no_overfitting_detected", reason=reason)
        return (False, reason)
