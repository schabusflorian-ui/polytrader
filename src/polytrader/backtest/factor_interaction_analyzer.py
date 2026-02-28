"""
Factor Interaction Analyzer - Test factor interactions and composite scores.

Implements Task 5 from the Factor Analysis Agent prompt:
- Factor Interaction Analysis
- Multi-factor composite score testing
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy import stats
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.backtest.factor_ic_analyzer import FactorICAnalyzer
from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel

logger = get_logger(__name__)


@dataclass
class FactorInteraction:
    """Interaction analysis result for a factor pair."""
    factor_a: str
    factor_b: str
    interaction_type: str  # "synergistic" or "redundant"
    ic_a_alone: float
    ic_a_when_b_high: float
    ic_a_when_b_low: float
    interpretation: str


@dataclass
class FactorInteractionReport:
    """Complete interaction analysis report."""
    significant_interactions: List[FactorInteraction] = field(default_factory=list)
    redundant_pairs: List[List[str]] = field(default_factory=list)
    composite_factor_ic: Dict[str, CompositeICResult] = field(default_factory=dict)


@dataclass
class CompositeICResult:
    """IC result for a composite factor."""
    factors: List[str]
    weights: Optional[List[float]]
    ic: float
    ic_std: float
    t_stat: float
    p_value: float
    significant: bool
    sample_size: int


class FactorInteractionAnalyzer:
    """
    Analyzes factor interactions and composite scores.
    
    Tests if factors work better in combination and identifies
    synergistic vs redundant factor pairs.
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize Factor Interaction Analyzer.
        
        Args:
            session: Database session
        """
        self.session = session
        self.factor_calculator = FactorCalculator(session)
        self.ic_analyzer = FactorICAnalyzer(session)
        
        logger.info("factor_interaction_analyzer_initialized")
    
    async def analyze_interactions(
        self,
        factor_pairs: List[Tuple[str, str]],
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
    ) -> FactorInteractionReport:
        """
        Analyze interactions between factor pairs.
        
        Args:
            factor_pairs: List of (factor_a, factor_b) tuples to test
            min_markets: Minimum markets required
            reference_date: Reference date for analysis
        
        Returns:
            FactorInteractionReport with interaction results
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "interaction_analysis_started",
            n_pairs=len(factor_pairs)
        )
        
        significant_interactions = []
        redundant_pairs = []
        
        for factor_a, factor_b in factor_pairs:
            try:
                interaction = await self._analyze_single_interaction(
                    factor_a,
                    factor_b,
                    min_markets,
                    reference_date
                )
                
                if interaction:
                    if interaction.interaction_type == "synergistic":
                        significant_interactions.append(interaction)
                    elif interaction.interaction_type == "redundant":
                        redundant_pairs.append([factor_a, factor_b])
            except Exception as e:
                logger.error(
                    "interaction_analysis_failed",
                    factor_a=factor_a,
                    factor_b=factor_b,
                    error=str(e),
                    exc_info=True
                )
        
        logger.info(
            "interaction_analysis_complete",
            significant=len(significant_interactions),
            redundant=len(redundant_pairs)
        )
        
        return FactorInteractionReport(
            significant_interactions=significant_interactions,
            redundant_pairs=redundant_pairs
        )
    
    async def test_composite_ic(
        self,
        factors: List[str],
        weights: Optional[List[float]] = None,
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
    ) -> CompositeICResult:
        """
        Test IC of a composite factor (weighted combination).
        
        Args:
            factors: List of factor names to combine
            weights: Optional weights for each factor (default: equal weight)
            min_markets: Minimum markets required
            reference_date: Reference date for analysis
        
        Returns:
            CompositeICResult with composite IC metrics
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        if weights is None:
            weights = [1.0 / len(factors)] * len(factors)
        
        if len(weights) != len(factors):
            raise ValueError("Weights length must match factors length")
        
        logger.info(
            "composite_ic_test_started",
            factors=factors,
            weights=weights
        )
        
        # Get resolved markets
        markets = await self.ic_analyzer._get_resolved_markets("to_resolution", reference_date)
        
        if len(markets) < min_markets:
            logger.warning("insufficient_markets_for_composite", count=len(markets))
            return CompositeICResult(
                factors=factors,
                weights=weights,
                ic=0.0,
                ic_std=0.0,
                t_stat=0.0,
                p_value=1.0,
                significant=False,
                sample_size=0
            )
        
        # Calculate composite scores
        composite_scores = []
        forward_returns = []
        
        for market in markets:
            try:
                outcome_id = market.outcomes[0].id if market.outcomes else None
                if not outcome_id:
                    continue
                
                factors_obj = await self.factor_calculator.calculate_factors(
                    market,
                    outcome_id,
                    reference_date=reference_date
                )
                
                # Calculate weighted composite score
                composite_score = 0.0
                all_valid = True
                
                for factor_name, weight in zip(factors, weights):
                    factor_value = self._get_factor_value(factors_obj, factor_name)
                    if factor_value is None:
                        all_valid = False
                        break
                    composite_score += weight * factor_value
                
                if not all_valid:
                    continue
                
                # Get forward return
                from polytrader.data.storage.models import OutcomeModel
                winning_outcome = await self.session.get(OutcomeModel, market.resolved_outcome_id)
                if not winning_outcome:
                    continue
                
                outcome_won = (winning_outcome.id == outcome_id)
                forward_return = 1.0 if outcome_won else 0.0
                
                composite_scores.append(composite_score)
                forward_returns.append(forward_return)
                
            except Exception as e:
                logger.debug("composite_score_calculation_failed", market=market.id, error=str(e))
                continue
        
        if len(composite_scores) < 10:
            logger.warning("insufficient_composite_scores", count=len(composite_scores))
            return CompositeICResult(
                factors=factors,
                weights=weights,
                ic=0.0,
                ic_std=0.0,
                t_stat=0.0,
                p_value=1.0,
                significant=False,
                sample_size=len(composite_scores)
            )
        
        # Calculate IC
        ic, t_stat, p_value = self.ic_analyzer._calculate_spearman_ic(
            np.array(composite_scores),
            np.array(forward_returns)
        )
        
        ic_std = self.ic_analyzer._bootstrap_ic_std(composite_scores, forward_returns)
        
        return CompositeICResult(
            factors=factors,
            weights=weights,
            ic=float(ic),
            ic_std=float(ic_std),
            t_stat=float(t_stat),
            p_value=float(p_value),
            significant=p_value < 0.05,
            sample_size=len(composite_scores)
        )
    
    async def _analyze_single_interaction(
        self,
        factor_a: str,
        factor_b: str,
        min_markets: int,
        reference_date: datetime
    ) -> Optional[FactorInteraction]:
        """Analyze interaction between two factors."""
        # Get resolved markets
        markets = await self.ic_analyzer._get_resolved_markets("to_resolution", reference_date)
        
        if len(markets) < min_markets:
            return None
        
        # Calculate IC of A alone
        ic_report_a = await self.ic_analyzer.calculate_factor_ic(
            factors=[factor_a],
            lookforward_period="to_resolution",
            min_markets=min_markets,
            reference_date=reference_date
        )
        ic_a_alone = ic_report_a.factor_rankings[0].ic if ic_report_a.factor_rankings else 0.0
        
        # Calculate IC of A when B is high/low
        markets_high_b = []
        markets_low_b = []
        
        factor_b_scores = []
        for market in markets:
            try:
                outcome_id = market.outcomes[0].id if market.outcomes else None
                if not outcome_id:
                    continue
                
                factors_obj = await self.factor_calculator.calculate_factors(
                    market,
                    outcome_id,
                    reference_date=reference_date
                )
                
                factor_b_value = self._get_factor_value(factors_obj, factor_b)
                if factor_b_value is not None:
                    factor_b_scores.append((market, factor_b_value))
            except (ValueError, KeyError, AttributeError, TypeError):
                continue
        
        if len(factor_b_scores) < min_markets:
            return None
        
        # Split by median of factor B
        factor_b_values = [score for _, score in factor_b_scores]
        median_b = np.median(factor_b_values)
        
        for market, score in factor_b_scores:
            if score >= median_b:
                markets_high_b.append(market)
            else:
                markets_low_b.append(market)
        
        # Calculate IC of A when B is high
        ic_a_high_b = 0.0
        if len(markets_high_b) >= min_markets // 2:
            ic_result = await self.ic_analyzer._calculate_single_factor_ic(
                factor_a,
                markets_high_b,
                "to_resolution",
                reference_date
            )
            if ic_result:
                ic_a_high_b = ic_result.ic
        
        # Calculate IC of A when B is low
        ic_a_low_b = 0.0
        if len(markets_low_b) >= min_markets // 2:
            ic_result = await self.ic_analyzer._calculate_single_factor_ic(
                factor_a,
                markets_low_b,
                "to_resolution",
                reference_date
            )
            if ic_result:
                ic_a_low_b = ic_result.ic
        
        # Determine interaction type
        interaction_effect = abs(ic_a_high_b - ic_a_low_b)
        
        if interaction_effect > 0.05:  # Significant difference
            if abs(ic_a_high_b) > abs(ic_a_alone):
                interaction_type = "synergistic"
                interpretation = f"{factor_a} works better when {factor_b} is high"
            else:
                interaction_type = "redundant"
                interpretation = f"{factor_a} and {factor_b} are highly correlated"
        else:
            interaction_type = "redundant"
            interpretation = f"{factor_a} and {factor_b} show no interaction"
        
        return FactorInteraction(
            factor_a=factor_a,
            factor_b=factor_b,
            interaction_type=interaction_type,
            ic_a_alone=ic_a_alone,
            ic_a_when_b_high=ic_a_high_b,
            ic_a_when_b_low=ic_a_low_b,
            interpretation=interpretation
        )
    
    def _get_factor_value(self, factors: MarketFactors, factor_name: str) -> Optional[float]:
        """Extract factor value from MarketFactors dataclass."""
        return getattr(factors, factor_name, None)
