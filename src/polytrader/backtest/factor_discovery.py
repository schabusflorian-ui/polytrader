"""
Factor Discovery - Systematic testing framework for new factor ideas.

Implements Task 8 from the Factor Analysis Agent prompt:
- New Factor Discovery
- Data snooping prevention
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.backtest.factor_ic_analyzer import FactorICAnalyzer
from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel

logger = get_logger(__name__)


@dataclass
class FactorDiscoveryResult:
    """Result of testing a new factor."""
    factor_name: str
    definition: str
    calculation: str
    ic: float
    ic_std: float
    t_stat: float
    p_value: float
    significant: bool
    train_ic: float
    test_ic: float
    data_snooping_detected: bool
    recommended_for_production: bool
    sample_size: int


@dataclass
class FactorDiscoveryReport:
    """Complete factor discovery report."""
    tested_factors: Dict[str, FactorDiscoveryResult] = field(default_factory=dict)
    promising_factors: List[str] = field(default_factory=list)
    rejected_factors: List[Dict[str, str]] = field(default_factory=list)


class FactorDiscovery:
    """
    Systematic framework for testing new factor ideas.
    
    Prevents data snooping by using holdout sets and
    validates factors with out-of-sample testing.
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize Factor Discovery.
        
        Args:
            session: Database session
        """
        self.session = session
        self.factor_calculator = FactorCalculator(session)
        self.ic_analyzer = FactorICAnalyzer(session)
        
        logger.info("factor_discovery_initialized")
    
    async def test_new_factor(
        self,
        factor_name: str,
        calculation_func: Callable[[MarketModel, str, datetime], Optional[float]],
        definition: str = "",
        calculation_description: str = "",
        holdout_ratio: float = 0.2,
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
    ) -> FactorDiscoveryResult:
        """
        Test a new factor idea.
        
        Args:
            factor_name: Name of the new factor
            calculation_func: Function that calculates factor value for a market
            definition: Human-readable definition of the factor
            calculation_description: Description of how factor is calculated
            holdout_ratio: Fraction of data to hold out for testing (default 20%)
            min_markets: Minimum markets required
            reference_date: Reference date for analysis
        
        Returns:
            FactorDiscoveryResult with test results
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "new_factor_test_started",
            factor=factor_name,
            holdout_ratio=holdout_ratio
        )
        
        # Get resolved markets
        markets = await self.ic_analyzer._get_resolved_markets("to_resolution", reference_date)
        
        if len(markets) < min_markets:
            logger.warning("insufficient_markets_for_discovery", count=len(markets))
            return FactorDiscoveryResult(
                factor_name=factor_name,
                definition=definition,
                calculation=calculation_description,
                ic=0.0,
                ic_std=0.0,
                t_stat=0.0,
                p_value=1.0,
                significant=False,
                train_ic=0.0,
                test_ic=0.0,
                data_snooping_detected=True,
                recommended_for_production=False,
                sample_size=len(markets)
            )
        
        # Split into train and test sets
        n_total = len(markets)
        n_test = int(n_total * holdout_ratio)
        n_train = n_total - n_test
        
        # Use chronological split (older = train, newer = test)
        markets_sorted = sorted(markets, key=lambda m: m.resolution_date or datetime.min.replace(tzinfo=timezone.utc))
        train_markets = markets_sorted[:n_train]
        test_markets = markets_sorted[n_train:]
        
        # Calculate factor scores and forward returns for train set
        train_scores = []
        train_returns = []
        
        for market in train_markets:
            try:
                outcome_id = market.outcomes[0].id if market.outcomes else None
                if not outcome_id:
                    continue
                
                factor_value = calculation_func(market, outcome_id, reference_date)
                if factor_value is None:
                    continue
                
                # Get forward return
                from polytrader.data.storage.models import OutcomeModel
                winning_outcome = await self.session.get(OutcomeModel, market.resolved_outcome_id)
                if not winning_outcome:
                    continue
                
                outcome_won = (winning_outcome.id == outcome_id)
                forward_return = 1.0 if outcome_won else 0.0
                
                train_scores.append(factor_value)
                train_returns.append(forward_return)
            except Exception as e:
                logger.debug("train_factor_calculation_failed", market=market.id, error=str(e))
                continue
        
        if len(train_scores) < 10:
            logger.warning("insufficient_train_data", count=len(train_scores))
            return FactorDiscoveryResult(
                factor_name=factor_name,
                definition=definition,
                calculation=calculation_description,
                ic=0.0,
                ic_std=0.0,
                t_stat=0.0,
                p_value=1.0,
                significant=False,
                train_ic=0.0,
                test_ic=0.0,
                data_snooping_detected=True,
                recommended_for_production=False,
                sample_size=len(train_scores)
            )
        
        # Calculate train IC
        train_ic, train_t_stat, train_p_value = self.ic_analyzer._calculate_spearman_ic(
            np.array(train_scores),
            np.array(train_returns)
        )
        train_ic_std = self.ic_analyzer._bootstrap_ic_std(train_scores, train_returns)
        
        # Calculate factor scores and forward returns for test set
        test_scores = []
        test_returns = []
        
        for market in test_markets:
            try:
                outcome_id = market.outcomes[0].id if market.outcomes else None
                if not outcome_id:
                    continue
                
                factor_value = calculation_func(market, outcome_id, reference_date)
                if factor_value is None:
                    continue
                
                # Get forward return
                from polytrader.data.storage.models import OutcomeModel
                winning_outcome = await self.session.get(OutcomeModel, market.resolved_outcome_id)
                if not winning_outcome:
                    continue
                
                outcome_won = (winning_outcome.id == outcome_id)
                forward_return = 1.0 if outcome_won else 0.0
                
                test_scores.append(factor_value)
                test_returns.append(forward_return)
            except Exception as e:
                logger.debug("test_factor_calculation_failed", market=market.id, error=str(e))
                continue
        
        if len(test_scores) < 10:
            logger.warning("insufficient_test_data", count=len(test_scores))
            return FactorDiscoveryResult(
                factor_name=factor_name,
                definition=definition,
                calculation=calculation_description,
                ic=float(train_ic),
                ic_std=float(train_ic_std),
                t_stat=float(train_t_stat),
                p_value=float(train_p_value),
                significant=train_p_value < 0.05,
                train_ic=float(train_ic),
                test_ic=0.0,
                data_snooping_detected=True,
                recommended_for_production=False,
                sample_size=len(train_scores) + len(test_scores)
            )
        
        # Calculate test IC
        test_ic, test_t_stat, test_p_value = self.ic_analyzer._calculate_spearman_ic(
            np.array(test_scores),
            np.array(test_returns)
        )
        
        # Check for data snooping
        data_snooping = self._check_data_snooping(train_ic, test_ic, threshold=0.10)
        
        # Combined IC (for overall assessment)
        all_scores = train_scores + test_scores
        all_returns = train_returns + test_returns
        combined_ic, combined_t_stat, combined_p_value = self.ic_analyzer._calculate_spearman_ic(
            np.array(all_scores),
            np.array(all_returns)
        )
        combined_ic_std = self.ic_analyzer._bootstrap_ic_std(all_scores, all_returns)
        
        # Recommendation
        recommended = (
            not data_snooping and
            abs(test_ic) > 0.05 and
            test_p_value < 0.05 and
            abs(test_ic) >= abs(train_ic) * 0.7  # Test IC at least 70% of train IC
        )
        
        logger.info(
            "new_factor_test_complete",
            factor=factor_name,
            train_ic=train_ic,
            test_ic=test_ic,
            data_snooping=data_snooping,
            recommended=recommended
        )
        
        return FactorDiscoveryResult(
            factor_name=factor_name,
            definition=definition,
            calculation=calculation_description,
            ic=float(combined_ic),
            ic_std=float(combined_ic_std),
            t_stat=float(combined_t_stat),
            p_value=float(combined_p_value),
            significant=combined_p_value < 0.05,
            train_ic=float(train_ic),
            test_ic=float(test_ic),
            data_snooping_detected=data_snooping,
            recommended_for_production=recommended,
            sample_size=len(all_scores)
        )
    
    async def test_multiple_factors(
        self,
        factor_tests: List[Dict],
        holdout_ratio: float = 0.2,
        min_markets: int = 50,
    ) -> FactorDiscoveryReport:
        """
        Test multiple new factor ideas.
        
        Args:
            factor_tests: List of dicts with keys:
                - factor_name: str
                - calculation_func: Callable
                - definition: str (optional)
                - calculation_description: str (optional)
            holdout_ratio: Fraction of data to hold out
            min_markets: Minimum markets required
        
        Returns:
            FactorDiscoveryReport with all test results
        """
        logger.info("multi_factor_discovery_started", n_factors=len(factor_tests))
        
        tested_factors = {}
        for factor_test in factor_tests:
            try:
                result = await self.test_new_factor(
                    factor_name=factor_test["factor_name"],
                    calculation_func=factor_test["calculation_func"],
                    definition=factor_test.get("definition", ""),
                    calculation_description=factor_test.get("calculation_description", ""),
                    holdout_ratio=holdout_ratio,
                    min_markets=min_markets
                )
                tested_factors[result.factor_name] = result
            except Exception as e:
                logger.error(
                    "factor_test_failed",
                    factor=factor_test.get("factor_name", "unknown"),
                    error=str(e),
                    exc_info=True
                )
        
        # Separate promising and rejected factors
        promising = [
            name for name, result in tested_factors.items()
            if result.recommended_for_production
        ]
        
        rejected = [
            {
                "factor": name,
                "reason": self._get_rejection_reason(result)
            }
            for name, result in tested_factors.items()
            if not result.recommended_for_production
        ]
        
        logger.info(
            "multi_factor_discovery_complete",
            total=len(tested_factors),
            promising=len(promising),
            rejected=len(rejected)
        )
        
        return FactorDiscoveryReport(
            tested_factors=tested_factors,
            promising_factors=promising,
            rejected_factors=rejected
        )
    
    def _check_data_snooping(
        self,
        train_ic: float,
        test_ic: float,
        threshold: float = 0.10
    ) -> bool:
        """
        Check for data snooping (overfitting).
        
        Args:
            train_ic: IC on training set
            test_ic: IC on test set
            threshold: Maximum allowed difference (default 0.10)
        
        Returns:
            True if data snooping detected
        """
        if abs(train_ic) < 0.01:
            return False  # No signal to overfit
        
        # Check if test IC is significantly lower than train IC
        ic_drop = abs(train_ic) - abs(test_ic)
        ic_drop_ratio = ic_drop / abs(train_ic) if abs(train_ic) > 0 else 0.0
        
        # Data snooping if:
        # 1. Test IC is much lower than train IC (> threshold drop)
        # 2. Test IC has opposite sign
        snooping = (
            ic_drop_ratio > threshold or
            (train_ic > 0 and test_ic < 0) or
            (train_ic < 0 and test_ic > 0)
        )
        
        return snooping
    
    def _get_rejection_reason(self, result: FactorDiscoveryResult) -> str:
        """Get human-readable rejection reason."""
        if result.data_snooping_detected:
            return f"Data snooping detected (train IC={result.train_ic:.3f}, test IC={result.test_ic:.3f})"
        elif not result.significant:
            return f"IC not significant (p={result.p_value:.3f})"
        elif abs(result.test_ic) < 0.05:
            return f"Test IC too low ({result.test_ic:.3f})"
        else:
            return "Test IC significantly lower than train IC"
