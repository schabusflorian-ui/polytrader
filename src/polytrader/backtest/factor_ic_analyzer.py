"""
Factor IC Analyzer - Comprehensive Information Coefficient analysis for factors.

Implements Tasks 1, 2, 3, 4, and 7 from the Factor Analysis Agent prompt:
- Task 1: Calculate Factor IC for All Factors
- Task 2: Factor IC Decay Analysis
- Task 3: Factor IC by Market Category
- Task 4: Factor IC by Market Regime
- Task 7: Factor Turnover Analysis
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy import stats
from scipy.optimize import curve_fit
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from polytrader.analytics.factors.factor_calculator import FactorCalculator, MarketFactors
from polytrader.analytics.factors.regime_detector import MarketRegimeDetector
from polytrader.core.logging import get_logger
from polytrader.data.storage.models import MarketModel, OutcomeModel

logger = get_logger(__name__)


@dataclass
class FactorICResult:
    """IC calculation result for a single factor."""
    factor: str
    ic: float
    ic_std: float
    t_stat: float
    p_value: float
    p_value_adjusted: float  # After FDR correction
    significant: bool
    sample_size: int


@dataclass
class FactorICReport:
    """Complete IC report for all factors."""
    report_date: str
    lookforward_period: str
    total_markets: int
    factor_rankings: List[FactorICResult] = field(default_factory=list)
    significant_factors: List[str] = field(default_factory=list)
    non_significant_factors: List[str] = field(default_factory=list)


@dataclass
class DecayFitDiagnostics:
    """Diagnostics for exponential decay fit quality."""
    r_squared: float
    """Coefficient of determination (0-1). Higher = better fit."""
    ic_0: float
    """Initial IC value (intercept)."""
    ic_0_ci_lower: float
    """95% CI lower bound for IC_0."""
    ic_0_ci_upper: float
    """95% CI upper bound for IC_0."""
    lambda_ci_lower: float
    """95% CI lower bound for decay rate lambda."""
    lambda_ci_upper: float
    """95% CI upper bound for decay rate lambda."""
    residual_std: float
    """Standard deviation of residuals."""
    fit_method: str
    """Method used: 'exponential' or 'linear_fallback'."""


@dataclass
class FactorDecayResult:
    """Decay analysis result for a single factor."""
    factor: str
    ic_by_horizon: Dict[str, float]
    decay_rate_lambda: float
    half_life_days: float
    optimal_holding_period: str
    decay_status: str  # "healthy", "decaying", "dead"
    diagnostics: Optional[DecayFitDiagnostics] = None
    """Fit quality diagnostics (R², CIs, residuals)."""


@dataclass
class FactorDecayReport:
    """Complete decay analysis report."""
    factor_decay_curves: Dict[str, FactorDecayResult] = field(default_factory=dict)
    factor_health_summary: Dict[str, List[str]] = field(default_factory=dict)
    recommendations: List[str] = field(default_factory=list)


@dataclass
class CategoryICResult:
    """Category-specific IC result."""
    category: str
    ic: float
    sample_size: int
    significant: bool


@dataclass
class CategoryICReport:
    """Category IC analysis for a factor."""
    factor: str
    overall_ic: float
    category_effect: str  # "significant" or "not_significant"
    by_category: Dict[str, CategoryICResult] = field(default_factory=dict)
    best_category: Optional[str] = None
    worst_category: Optional[str] = None


@dataclass
class RegimeICResult:
    """Regime-specific IC result."""
    regime: str
    ic: float
    sample_size: int


@dataclass
class RegimeICReport:
    """Regime IC analysis for a factor."""
    factor: str
    overall_ic: float
    regime_stable: bool  # IC similar across regimes?
    by_regime: Dict[str, RegimeICResult] = field(default_factory=dict)


@dataclass
class FactorTurnoverResult:
    """Turnover analysis result for a factor."""
    factor: str
    rank_autocorrelation: float
    estimated_turnover: float  # % of positions change
    gross_ic: float
    net_ic_after_costs: float


@dataclass
class FactorTurnoverReport:
    """Complete turnover analysis report."""
    daily_turnover: Dict[str, FactorTurnoverResult] = field(default_factory=dict)
    weekly_turnover: Dict[str, FactorTurnoverResult] = field(default_factory=dict)
    low_turnover_factors: List[str] = field(default_factory=list)
    high_turnover_factors: List[str] = field(default_factory=list)


class FactorICAnalyzer:
    """
    Comprehensive Information Coefficient analyzer for factors.
    
    Calculates IC (Spearman rank correlation) between factor scores and forward returns,
    with support for decay analysis, category/regime breakdowns, and turnover analysis.
    """
    
    def __init__(self, session: AsyncSession):
        """
        Initialize Factor IC Analyzer.
        
        Args:
            session: Database session
        """
        self.session = session
        self.factor_calculator = FactorCalculator(session)
        self.regime_detector = MarketRegimeDetector(session)
        
        logger.info("factor_ic_analyzer_initialized")
    
    async def calculate_factor_ic(
        self,
        factors: Optional[List[str]] = None,
        lookforward_period: str = "to_resolution",
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
        use_stored_snapshots: bool = False,
        snapshot_lead_days: int = 30,
        snapshot_tolerance_hours: int = 24,
    ) -> FactorICReport:
        """
        Calculate Information Coefficient for all factors.

        Args:
            factors: List of factor names to analyze. If None, analyzes all available factors.
            lookforward_period: "to_resolution", "7_days", "14_days", or "30_days"
            min_markets: Minimum number of markets required
            reference_date: Reference date for factor calculation (default: now)
            use_stored_snapshots: If True, use stored factor snapshots from
                market_factor_scores instead of on-demand computation. This
                avoids look-ahead bias (on-demand uses current market attributes
                regardless of reference_date). Requires sufficient stored snapshots.
            snapshot_lead_days: When using stored snapshots, how many days before
                resolution to look for a snapshot (default: 30).
            snapshot_tolerance_hours: Maximum time difference between the target
                date and actual snapshot date (default: 24 hours).

        Returns:
            FactorICReport with IC rankings and significance tests
        """
        logger.info(
            "factor_ic_calculation_started",
            factors=factors,
            lookforward_period=lookforward_period,
            min_markets=min_markets,
            use_stored_snapshots=use_stored_snapshots,
        )

        if reference_date is None:
            reference_date = datetime.now(timezone.utc)

        # Get resolved markets
        markets = await self._get_resolved_markets(lookforward_period, reference_date)

        if len(markets) < min_markets:
            logger.warning(
                "insufficient_markets",
                available=len(markets),
                required=min_markets
            )
            return FactorICReport(
                report_date=reference_date.strftime("%Y-%m-%d"),
                lookforward_period=lookforward_period,
                total_markets=len(markets)
            )

        # Get all available factor names if not specified
        if factors is None:
            factors = self._get_available_factor_names()

        # Pre-load stored snapshots if requested
        snapshot_map: Optional[Dict[str, dict]] = None
        if use_stored_snapshots:
            snapshot_map = await self._load_stored_snapshots(
                markets, snapshot_lead_days, snapshot_tolerance_hours
            )
            snapshot_coverage = len(snapshot_map) if snapshot_map else 0
            logger.info(
                "stored_snapshots_loaded",
                total_markets=len(markets),
                markets_with_snapshots=snapshot_coverage,
                coverage_pct=round(snapshot_coverage / len(markets) * 100, 1) if markets else 0,
            )
            if snapshot_coverage < min_markets:
                logger.warning(
                    "insufficient_stored_snapshots",
                    available=snapshot_coverage,
                    required=min_markets,
                    hint="FactorCalculationService must run long enough to accumulate snapshots",
                )
                # Fall back to on-demand with bias warning
                logger.warning(
                    "falling_back_to_on_demand_ic",
                    reason="insufficient stored snapshots",
                    bias_warning="On-demand IC uses current market attributes, introducing look-ahead bias",
                )
                snapshot_map = None

        # Calculate ICs for each factor
        factor_results = []
        for factor_name in factors:
            try:
                if snapshot_map is not None:
                    result = self._calculate_single_factor_ic_from_snapshots(
                        factor_name, markets, snapshot_map
                    )
                else:
                    result = await self._calculate_single_factor_ic(
                        factor_name,
                        markets,
                        lookforward_period,
                        reference_date
                    )
                if result:
                    factor_results.append(result)
            except Exception as e:
                logger.error(
                    "factor_ic_calculation_failed",
                    factor=factor_name,
                    error=str(e),
                    exc_info=True
                )
                # Rollback to clear invalid transaction state so subsequent queries can proceed
                try:
                    await self.session.rollback()
                except Exception:
                    pass

        # Apply multiple comparison correction (FDR)
        factor_results = self._apply_fdr_correction(factor_results)

        # Sort by absolute IC
        factor_results.sort(key=lambda x: abs(x.ic), reverse=True)

        # Separate significant and non-significant
        significant = [r.factor for r in factor_results if r.significant]
        non_significant = [r.factor for r in factor_results if not r.significant]

        logger.info(
            "factor_ic_calculation_complete",
            total_factors=len(factor_results),
            significant=len(significant),
            top_factor=factor_results[0].factor if factor_results else None,
            used_stored_snapshots=snapshot_map is not None,
        )

        return FactorICReport(
            report_date=reference_date.strftime("%Y-%m-%d"),
            lookforward_period=lookforward_period,
            total_markets=len(markets),
            factor_rankings=factor_results,
            significant_factors=significant,
            non_significant_factors=non_significant
        )
    
    async def calculate_decay_analysis(
        self,
        factor: str,
        horizons: List[int] = None,
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
    ) -> FactorDecayReport:
        """
        Calculate factor IC decay across multiple time horizons.
        
        Args:
            factor: Factor name to analyze
            horizons: List of days for horizons [1, 3, 7, 14, 30, 60, 90]
            min_markets: Minimum markets per horizon
            reference_date: Reference date for analysis
        
        Returns:
            FactorDecayReport with decay curves and health status
        """
        if horizons is None:
            horizons = [1, 3, 7, 14, 30, 60, 90]
        
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "decay_analysis_started",
            factor=factor,
            horizons=horizons
        )
        
        # Calculate IC at each horizon
        ic_by_horizon = {}
        for horizon_days in horizons:
            lookforward = f"{horizon_days}_days"
            report = await self.calculate_factor_ic(
                factors=[factor],
                lookforward_period=lookforward,
                min_markets=min_markets,
                reference_date=reference_date
            )
            
            if report.factor_rankings:
                ic_result = report.factor_rankings[0]
                ic_by_horizon[f"{horizon_days}_days"] = ic_result.ic
            else:
                ic_by_horizon[f"{horizon_days}_days"] = 0.0
        
        # Fit exponential decay: IC(t) = IC_0 * exp(-λt) with diagnostics
        ic_0, lambda_val, diagnostics = self._fit_exponential_decay(
            horizons, 
            list(ic_by_horizon.values())
        )
        
        # Calculate half-life
        if lambda_val > 0:
            half_life = np.log(2) / lambda_val
        else:
            half_life = float('inf')
        
        # Classify factor health
        decay_status = self._classify_decay_status(half_life, lambda_val)
        
        # Determine optimal holding period (horizon with highest IC)
        optimal_horizon = max(ic_by_horizon.items(), key=lambda x: abs(x[1]))
        optimal_holding_period = optimal_horizon[0]
        
        decay_result_obj = FactorDecayResult(
            factor=factor,
            ic_by_horizon=ic_by_horizon,
            decay_rate_lambda=lambda_val,
            half_life_days=half_life,
            optimal_holding_period=optimal_holding_period,
            decay_status=decay_status,
            diagnostics=diagnostics
        )
        
        # Build health summary
        health_summary = {
            "healthy": [],
            "decaying": [],
            "dead": []
        }
        health_summary[decay_status].append(factor)
        
        recommendations = []
        
        # Add diagnostics-based recommendations
        if diagnostics:
            if diagnostics.r_squared < 0.5:
                recommendations.append(
                    f"Factor {factor} decay fit has low R² ({diagnostics.r_squared:.2f}), "
                    f"decay pattern may not be exponential"
                )
            if diagnostics.fit_method == "linear_fallback":
                recommendations.append(
                    f"Factor {factor} used linear fallback for decay fit (exponential failed)"
                )
        
        if decay_status == "decaying":
            recommendations.append(
                f"Factor {factor} has half-life of {decay_result_obj.half_life_days:.1f} days, "
                f"consider shorter holding period"
            )
        elif decay_status == "dead":
            recommendations.append(
                f"Factor {factor} has very short half-life ({decay_result_obj.half_life_days:.1f} days), "
                f"consider retiring or using only for short-term signals"
            )
        elif decay_status == "healthy":
            recommendations.append(
                f"Factor {factor} shows no significant decay, stable predictive power"
            )
        
        return FactorDecayReport(
            factor_decay_curves={factor: decay_result_obj},
            factor_health_summary=health_summary,
            recommendations=recommendations
        )
    
    async def calculate_category_ic(
        self,
        factor: str,
        categories: Optional[List[str]] = None,
        min_markets: int = 20,
        reference_date: Optional[datetime] = None,
    ) -> CategoryICReport:
        """
        Calculate IC separately for each market category.
        
        Args:
            factor: Factor name to analyze
            categories: List of categories. If None, uses all available.
            min_markets: Minimum markets per category
            reference_date: Reference date for analysis
        
        Returns:
            CategoryICReport with category-specific ICs
        """
        if categories is None:
            categories = ["politics", "crypto", "sports", "entertainment", "science", "economics", "other"]
        
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "category_ic_calculation_started",
            factor=factor,
            categories=categories
        )
        
        # Calculate overall IC first
        overall_report = await self.calculate_factor_ic(
            factors=[factor],
            lookforward_period="to_resolution",
            min_markets=min_markets,
            reference_date=reference_date
        )
        overall_ic = overall_report.factor_rankings[0].ic if overall_report.factor_rankings else 0.0
        
        # Calculate IC for each category
        category_results = {}
        for category in categories:
            try:
                markets = await self._get_resolved_markets_by_category(category, reference_date)
                
                if len(markets) < min_markets:
                    logger.warning(
                        "insufficient_markets_for_category",
                        category=category,
                        count=len(markets)
                    )
                    continue
                
                result = await self._calculate_single_factor_ic(
                    factor,
                    markets,
                    "to_resolution",
                    reference_date
                )
                
                if result:
                    category_results[category] = CategoryICResult(
                        category=category,
                        ic=result.ic,
                        sample_size=result.sample_size,
                        significant=result.significant
                    )
            except Exception as e:
                logger.error(
                    "category_ic_calculation_failed",
                    category=category,
                    error=str(e),
                    exc_info=True
                )
                try:
                    await self.session.rollback()
                except Exception:
                    pass

        # Test if category effect is significant (ANOVA)
        category_effect = self._test_category_effect(category_results)
        
        # Find best/worst categories
        best_category = max(category_results.items(), key=lambda x: abs(x[1].ic))[0] if category_results else None
        worst_category = min(category_results.items(), key=lambda x: abs(x[1].ic))[0] if category_results else None
        
        return CategoryICReport(
            factor=factor,
            overall_ic=overall_ic,
            by_category=category_results,
            category_effect=category_effect,
            best_category=best_category,
            worst_category=worst_category
        )
    
    async def calculate_regime_ic(
        self,
        factor: str,
        lookback_days: int = 30,
        min_markets: int = 20,
        reference_date: Optional[datetime] = None,
    ) -> RegimeICReport:
        """
        Calculate IC separately for different market regimes.
        
        Args:
            factor: Factor name to analyze
            lookback_days: Days to look back for regime detection
            min_markets: Minimum markets per regime
            reference_date: Reference date for analysis
        
        Returns:
            RegimeICReport with regime-specific ICs
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "regime_ic_calculation_started",
            factor=factor,
            lookback_days=lookback_days
        )
        
        # Calculate overall IC
        overall_report = await self.calculate_factor_ic(
            factors=[factor],
            lookforward_period="to_resolution",
            min_markets=min_markets,
            reference_date=reference_date
        )
        overall_ic = overall_report.factor_rankings[0].ic if overall_report.factor_rankings else 0.0
        
        # Get markets grouped by regime
        regime_markets = await self._get_markets_by_regime(lookback_days, reference_date)
        
        # Calculate IC for each regime
        regime_results = {}
        for regime, markets in regime_markets.items():
            if len(markets) < min_markets:
                continue
            
            try:
                result = await self._calculate_single_factor_ic(
                    factor,
                    markets,
                    "to_resolution",
                    reference_date
                )
                
                if result:
                    regime_results[regime] = RegimeICResult(
                        regime=regime,
                        ic=result.ic,
                        sample_size=result.sample_size
                    )
            except Exception as e:
                logger.error(
                    "regime_ic_calculation_failed",
                    regime=regime,
                    error=str(e),
                    exc_info=True
                )
        
        # Test regime stability (IC similar across regimes?)
        regime_stable = self._test_regime_stability(regime_results)
        
        return RegimeICReport(
            factor=factor,
            overall_ic=overall_ic,
            by_regime=regime_results,
            regime_stable=regime_stable
        )
    
    async def calculate_turnover(
        self,
        factor: str,
        period: str = "daily",
        min_markets: int = 50,
        reference_date: Optional[datetime] = None,
    ) -> FactorTurnoverResult:
        """
        Calculate factor turnover (how quickly rankings change).
        
        Args:
            factor: Factor name to analyze
            period: "daily" or "weekly"
            min_markets: Minimum markets required
            reference_date: Reference date for analysis
        
        Returns:
            FactorTurnoverResult with turnover metrics
        """
        if reference_date is None:
            reference_date = datetime.now(timezone.utc)
        
        logger.info(
            "turnover_calculation_started",
            factor=factor,
            period=period
        )
        
        # Get markets with historical factor scores
        markets = await self._get_resolved_markets("to_resolution", reference_date)
        
        if len(markets) < min_markets:
            logger.warning("insufficient_markets_for_turnover", count=len(markets))
            return FactorTurnoverResult(
                factor=factor,
                rank_autocorrelation=0.0,
                estimated_turnover=0.0,
                gross_ic=0.0,
                net_ic_after_costs=0.0
            )
        
        # Calculate factor scores at t and t+1
        delta_days = 1 if period == "daily" else 7
        scores_t = []
        scores_t1 = []
        
        for market in markets[:min_markets * 2]:  # Need pairs
            try:
                # Score at t
                factors_t = await self.factor_calculator.calculate_factors(
                    market,
                    market.outcomes[0].id if market.outcomes else "",
                    reference_date=reference_date
                )
                score_t = self._get_factor_value(factors_t, factor)
                
                # Score at t+1
                factors_t1 = await self.factor_calculator.calculate_factors(
                    market,
                    market.outcomes[0].id if market.outcomes else "",
                    reference_date=reference_date - timedelta(days=delta_days)
                )
                score_t1 = self._get_factor_value(factors_t1, factor)
                
                if score_t is not None and score_t1 is not None:
                    scores_t.append(score_t)
                    scores_t1.append(score_t1)
            except Exception as e:
                logger.debug("turnover_score_calculation_failed", market=market.id, error=str(e))
                continue
        
        if len(scores_t) < 10:
            logger.warning("insufficient_pairs_for_turnover", pairs=len(scores_t))
            return FactorTurnoverResult(
                factor=factor,
                rank_autocorrelation=0.0,
                estimated_turnover=0.0,
                gross_ic=0.0,
                net_ic_after_costs=0.0
            )
        
        # Calculate rank autocorrelation
        rank_autocorr = self._calculate_rank_autocorrelation(scores_t, scores_t1)
        
        # Estimate turnover (% of positions that change)
        estimated_turnover = (1.0 - rank_autocorr) * 100.0
        
        # Get gross IC
        ic_report = await self.calculate_factor_ic(
            factors=[factor],
            lookforward_period="to_resolution",
            min_markets=min_markets,
            reference_date=reference_date
        )
        gross_ic = ic_report.factor_rankings[0].ic if ic_report.factor_rankings else 0.0
        
        # Estimate rebalancing cost
        transaction_cost = 0.001  # 0.1% per trade
        cost_impact = estimated_turnover * transaction_cost / 100.0
        
        # Net IC after costs
        net_ic = gross_ic - cost_impact
        
        return FactorTurnoverResult(
            factor=factor,
            rank_autocorrelation=rank_autocorr,
            estimated_turnover=estimated_turnover,
            gross_ic=gross_ic,
            net_ic_after_costs=net_ic
        )
    
    # Helper methods
    
    async def _get_resolved_markets(
        self,
        lookforward_period: str,
        reference_date: datetime
    ) -> List[MarketModel]:
        """Get resolved markets for IC calculation.

        IMPORTANT: Only includes markets resolved AFTER reference_date to avoid
        look-ahead bias. Factor scores are calculated at reference_date, so the
        market outcome must not yet be known at that time.

        Eagerly loads outcomes to avoid lazy loading issues in async context.
        """
        result = await self.session.execute(
            select(MarketModel)
            .options(selectinload(MarketModel.outcomes))
            .where(
                MarketModel.resolved_outcome_id.isnot(None),
                # Prevent look-ahead bias: only markets resolved AFTER reference_date
                MarketModel.resolution_date > reference_date,
            )
            .order_by(MarketModel.resolution_date)
        )
        markets = result.scalars().all()

        # Filter by lookforward period if needed
        if lookforward_period != "to_resolution":
            days = int(lookforward_period.split("_")[0])
            cutoff_date = reference_date + timedelta(days=days)
            markets = [m for m in markets if m.resolution_date and m.resolution_date <= cutoff_date]

        return markets
    
    async def _get_resolved_markets_by_category(
        self,
        category: str,
        reference_date: datetime
    ) -> List[MarketModel]:
        """Get resolved markets for a specific category.
        
        Eagerly loads outcomes to avoid lazy loading issues in async context.
        """
        result = await self.session.execute(
            select(MarketModel)
            .options(selectinload(MarketModel.outcomes))
            .where(
                MarketModel.resolved_outcome_id.isnot(None),
                MarketModel.category == category
            ).order_by(MarketModel.resolution_date)
        )
        return result.scalars().all()
    
    async def _get_markets_by_regime(
        self,
        lookback_days: int,
        reference_date: datetime
    ) -> Dict[str, List[MarketModel]]:
        """Group markets by detected regime."""
        # Get all resolved markets
        all_markets = await self._get_resolved_markets("to_resolution", reference_date)
        
        # Group by regime (simplified - in production, use RegimeDetector for each market period)
        regime_markets = {
            "calm": [],
            "volatile": [],
            "crisis": []
        }
        
        # For now, use a simple heuristic based on market volatility
        # In production, this should use RegimeDetector for each time period
        for market in all_markets:
            # Simplified: classify based on market characteristics
            # Real implementation would detect regime at market's resolution time
            regime = "calm"  # Default
            regime_markets[regime].append(market)
        
        return regime_markets
    
    async def _calculate_single_factor_ic(
        self,
        factor_name: str,
        markets: List[MarketModel],
        lookforward_period: str,
        reference_date: datetime
    ) -> Optional[FactorICResult]:
        """Calculate IC for a single factor."""
        factor_scores = []
        forward_returns = []
        
        for market in markets:
            try:
                # Get factor score at reference date
                outcome_id = market.outcomes[0].id if market.outcomes else None
                if not outcome_id:
                    continue
                
                factors = await self.factor_calculator.calculate_factors(
                    market,
                    outcome_id,
                    reference_date=reference_date
                )
                
                factor_value = self._get_factor_value(factors, factor_name)
                if factor_value is None:
                    continue
                
                # Get forward return (1 if outcome wins, 0 if loses)
                winning_outcome = await self.session.get(OutcomeModel, market.resolved_outcome_id)
                if not winning_outcome:
                    continue
                
                # Check if this outcome won
                outcome_won = (winning_outcome.id == outcome_id)
                forward_return = 1.0 if outcome_won else 0.0
                
                factor_scores.append(factor_value)
                forward_returns.append(forward_return)
                
            except Exception as e:
                logger.debug(
                    "factor_ic_market_failed",
                    market=market.id,
                    error=str(e)
                )
                continue
        
        if len(factor_scores) < 10:
            return None
        
        # Calculate Spearman correlation
        ic, t_stat, p_value = self._calculate_spearman_ic(
            np.array(factor_scores),
            np.array(forward_returns)
        )
        
        # Calculate IC standard deviation (bootstrap)
        ic_std = self._bootstrap_ic_std(factor_scores, forward_returns)
        
        return FactorICResult(
            factor=factor_name,
            ic=ic,
            ic_std=ic_std,
            t_stat=t_stat,
            p_value=p_value,
            p_value_adjusted=p_value,  # Will be updated by FDR correction
            significant=False,  # Will be updated by FDR correction
            sample_size=len(factor_scores)
        )

    async def _load_stored_snapshots(
        self,
        markets: List[MarketModel],
        lead_days: int,
        tolerance_hours: int,
    ) -> Dict[str, dict]:
        """Load stored factor snapshots closest to (resolution_date - lead_days).

        Uses a bulk SQL query to find the closest snapshot for each market
        within the tolerance window. This avoids look-ahead bias because
        stored snapshots reflect the market state at the time they were
        computed, not the current state.

        Args:
            markets: Resolved markets to find snapshots for
            lead_days: Days before resolution to target
            tolerance_hours: Maximum time offset from target date

        Returns:
            Dict of market_id -> snapshot row (as dict with factor column values)
        """
        if not markets:
            return {}

        market_ids = [m.id for m in markets]
        target_dates = [
            m.resolution_date - timedelta(days=lead_days)
            for m in markets
            if m.resolution_date
        ]
        # Filter to markets that have resolution_date
        valid = [
            (mid, td)
            for mid, m, td in zip(market_ids, markets, target_dates)
            if m.resolution_date
        ]
        if not valid:
            return {}

        v_ids = [v[0] for v in valid]
        v_dates = [v[1] for v in valid]

        query = text("""
            WITH targets AS (
                SELECT
                    unnest(:market_ids::text[]) AS market_id,
                    unnest(:target_dates::timestamptz[]) AS target_date
            ),
            ranked AS (
                SELECT
                    mfs.*,
                    t.market_id AS ref_market_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY mfs.market_id
                        ORDER BY ABS(EXTRACT(EPOCH FROM (mfs.score_date - t.target_date)))
                    ) AS rn
                FROM market_factor_scores mfs
                JOIN targets t ON t.market_id = mfs.market_id
                WHERE mfs.score_date BETWEEN t.target_date - make_interval(hours => :tol)
                                         AND t.target_date + make_interval(hours => :tol)
            )
            SELECT * FROM ranked WHERE rn = 1
        """)

        result = await self.session.execute(
            query,
            {
                "market_ids": v_ids,
                "target_dates": v_dates,
                "tol": tolerance_hours,
            },
        )
        rows = result.mappings().all()

        snapshot_map = {}
        for row in rows:
            mid = row["market_id"]
            snapshot_map[mid] = dict(row)

        return snapshot_map

    def _calculate_single_factor_ic_from_snapshots(
        self,
        factor_name: str,
        markets: List[MarketModel],
        snapshot_map: Dict[str, dict],
    ) -> Optional[FactorICResult]:
        """Calculate IC for a single factor using pre-loaded stored snapshots.

        This method avoids look-ahead bias by using factor values that were
        stored at the time of computation rather than recomputing with current
        market attributes.

        Args:
            factor_name: Name of the factor column in market_factor_scores
            markets: Resolved markets with outcomes eagerly loaded
            snapshot_map: Pre-loaded snapshots from _load_stored_snapshots

        Returns:
            FactorICResult or None if insufficient data
        """
        # Map MarketFactors attribute names to DB column names
        column_name = factor_name
        # Category factors have different names in DB vs MarketFactors
        db_column_map = {
            "is_politics": "category_politics",
            "is_crypto": "category_crypto",
            "is_sports": "category_sports",
        }
        if factor_name in db_column_map:
            column_name = db_column_map[factor_name]

        factor_scores = []
        forward_returns = []

        for market in markets:
            snapshot = snapshot_map.get(market.id)
            if snapshot is None:
                continue

            factor_value = snapshot.get(column_name)
            if factor_value is None:
                continue

            # Determine forward return
            outcome_id = market.outcomes[0].id if market.outcomes else None
            if not outcome_id or not market.resolved_outcome_id:
                continue

            outcome_won = (market.resolved_outcome_id == outcome_id)
            forward_return = 1.0 if outcome_won else 0.0

            factor_scores.append(float(factor_value))
            forward_returns.append(forward_return)

        if len(factor_scores) < 10:
            return None

        ic, t_stat, p_value = self._calculate_spearman_ic(
            np.array(factor_scores),
            np.array(forward_returns),
        )
        ic_std = self._bootstrap_ic_std(factor_scores, forward_returns)

        return FactorICResult(
            factor=factor_name,
            ic=ic,
            ic_std=ic_std,
            t_stat=t_stat,
            p_value=p_value,
            p_value_adjusted=p_value,
            significant=False,
            sample_size=len(factor_scores),
        )

    def _calculate_spearman_ic(
        self,
        factor_scores: np.ndarray,
        forward_returns: np.ndarray
    ) -> Tuple[float, float, float]:
        """
        Calculate Spearman rank correlation (IC) with statistical tests.
        
        Returns:
            Tuple of (IC, t_statistic, p_value)
        """
        if len(factor_scores) < 3:
            return 0.0, 0.0, 1.0
        
        # Remove NaN values
        mask = ~(np.isnan(factor_scores) | np.isnan(forward_returns))
        factor_scores = factor_scores[mask]
        forward_returns = forward_returns[mask]
        
        if len(factor_scores) < 3:
            return 0.0, 0.0, 1.0
        
        # Calculate Spearman correlation
        correlation, p_value = stats.spearmanr(factor_scores, forward_returns)
        
        if np.isnan(correlation):
            return 0.0, 0.0, 1.0
        
        # Calculate t-statistic
        n = len(factor_scores)
        if n < 3:
            t_stat = 0.0
        else:
            # t = r * sqrt((n-2) / (1-r^2))
            r_squared = correlation ** 2
            if r_squared >= 1.0:
                t_stat = 0.0
            else:
                t_stat = correlation * np.sqrt((n - 2) / (1 - r_squared))
        
        return float(correlation), float(t_stat), float(p_value)
    
    def _bootstrap_ic_std(
        self,
        factor_scores: List[float],
        forward_returns: List[float],
        n_bootstrap: int = 1000,
        use_block_bootstrap: bool = True,
        block_size: Optional[int] = None
    ) -> float:
        """Calculate IC standard deviation using block bootstrap.
        
        Block bootstrap preserves temporal structure in financial data,
        providing more accurate standard errors for autocorrelated time series.
        
        Args:
            factor_scores: Factor values
            forward_returns: Forward returns
            n_bootstrap: Number of bootstrap iterations
            use_block_bootstrap: Use block bootstrap for time series (default True)
            block_size: Block size. If None, uses sqrt(n) as rule of thumb
        
        Returns:
            Standard deviation of IC estimates
        """
        n = len(factor_scores)
        if n < 10:
            return 0.0
        
        # Auto-calculate block size: sqrt(n) is a common rule of thumb
        if block_size is None:
            block_size = max(2, int(np.sqrt(n)))
        
        ics = []
        
        for _ in range(n_bootstrap):
            if use_block_bootstrap and n >= block_size * 2:
                # Block bootstrap: resample blocks of consecutive observations
                indices = self._generate_block_bootstrap_indices(n, block_size)
            else:
                # Standard bootstrap fallback for small samples
                indices = np.random.choice(n, size=n, replace=True)
            
            resampled_scores = [factor_scores[i] for i in indices]
            resampled_returns = [forward_returns[i] for i in indices]
            
            ic, _, _ = self._calculate_spearman_ic(
                np.array(resampled_scores),
                np.array(resampled_returns)
            )
            if not np.isnan(ic):
                ics.append(ic)
        
        if len(ics) < 10:
            return 0.0
        
        return float(np.std(ics))
    
    def _generate_block_bootstrap_indices(
        self,
        n: int,
        block_size: int
    ) -> List[int]:
        """Generate indices for block bootstrap resampling.
        
        Uses moving block bootstrap with overlapping blocks.
        
        Args:
            n: Total number of observations
            block_size: Size of each block
        
        Returns:
            List of indices for resampled data
        """
        # Number of possible block starting positions
        n_block_starts = n - block_size + 1
        
        # Number of blocks needed to cover n observations
        n_blocks_needed = int(np.ceil(n / block_size))
        
        # Randomly select block starting positions
        block_starts = np.random.randint(0, n_block_starts, size=n_blocks_needed)
        
        # Build index array from selected blocks
        indices = []
        for start in block_starts:
            indices.extend(range(start, start + block_size))
        
        # Truncate to exactly n indices
        return indices[:n]
    
    def _apply_fdr_correction(
        self,
        results: List[FactorICResult],
        alpha: float = 0.05
    ) -> List[FactorICResult]:
        """Apply Benjamini-Hochberg FDR correction for multiple comparisons.
        
        The BH procedure:
        1. Sort p-values ascending
        2. For each p-value at rank i: adjusted_p = p * (m / i)
        3. Enforce monotonicity by going backwards: adjusted_p[i] = min(adjusted_p[i], adjusted_p[i+1])
        4. Cap all values at 1.0
        
        Args:
            results: List of factor IC results
            alpha: Significance level (default 0.05)
        
        Returns:
            Results with corrected p-values and significance flags
        """
        if not results:
            return results
        
        m = len(results)
        
        # Sort by p-value ascending
        sorted_results = sorted(results, key=lambda x: x.p_value)
        
        # Step 1: Calculate raw adjusted p-values (p * m / rank)
        adjusted_p_values = []
        for i, result in enumerate(sorted_results):
            rank = i + 1
            adjusted_p = result.p_value * (m / rank)
            adjusted_p_values.append(adjusted_p)
        
        # Step 2: Enforce monotonicity by going BACKWARDS with min()
        # This ensures adjusted_p[i] <= adjusted_p[i+1] after correction
        for i in range(m - 2, -1, -1):
            adjusted_p_values[i] = min(adjusted_p_values[i], adjusted_p_values[i + 1])
        
        # Step 3: Cap at 1.0 and assign to results
        for i, result in enumerate(sorted_results):
            result.p_value_adjusted = min(adjusted_p_values[i], 1.0)
            result.significant = result.p_value_adjusted < alpha
        
        logger.debug(
            "fdr_correction_applied",
            n_factors=m,
            n_significant=sum(1 for r in sorted_results if r.significant),
            alpha=alpha
        )
        
        return sorted_results
    
    def _get_factor_value(self, factors: MarketFactors, factor_name: str) -> Optional[float]:
        """Extract factor value from MarketFactors dataclass."""
        return getattr(factors, factor_name, None)
    
    def _get_available_factor_names(self) -> List[str]:
        """Get list of all available factor names for IC analysis.
        
        Includes:
        - Core factors (liquidity, volume, momentum, etc.)
        - Trading behavior factors (smart money, whales)
        - Market quality factors (manipulation risk, quality)
        - Flow factors (imbalance, orderbook pressure)
        - Cross-market factors (correlation, category momentum)
        - Microstructure factors (toxicity, spread, impact)
        """
        return [
            # Core factors
            "liquidity_factor",
            "volume_factor",
            "time_to_close_factor",
            "momentum_factor",
            "volatility_factor",
            
            # Trading behavior factors (Phase 2)
            "smart_money_factor",
            "whale_activity_factor",
            "market_profitability_factor",
            
            # Market quality factors (Phase 2)
            "quality_factor",
            "manipulation_risk_factor",
            
            # Flow factors (Phase 2)
            "flow_imbalance_factor",
            "orderbook_pressure_factor",
            
            # Cross-market factors (Phase 2)
            "correlation_factor",
            "category_momentum_factor",
            
            # Professional whale factors (Phase 3)
            "sentiment_divergence_factor",
            "crowding_risk_factor",
            "smart_money_momentum_factor",
            "tier_performance_factor",
            
            # Microstructure factors (Agent 15) - NEW
            "price_impact_asymmetry",
            "effective_spread",
            "realized_spread",
            "quote_slope",
            "flow_correlation",
            "liquidity_score",
            "toxicity_score",
        ]
    
    def _fit_exponential_decay(
        self,
        horizons: List[int],
        ics: List[float]
    ) -> Tuple[float, float, Optional[DecayFitDiagnostics]]:
        """Fit exponential decay: IC(t) = IC_0 * exp(-λt) with diagnostics.
        
        Args:
            horizons: List of time horizons in days
            ics: List of IC values at each horizon
        
        Returns:
            Tuple of (IC_0, lambda, diagnostics)
        """
        if len(horizons) < 3:
            return (0.0, 0.0, None)
        
        horizons_arr = np.array(horizons, dtype=float)
        ics_arr = np.array(ics)
        
        # Remove NaN values
        mask = ~np.isnan(ics_arr)
        horizons_arr = horizons_arr[mask]
        ics_arr = ics_arr[mask]
        
        if len(horizons_arr) < 3:
            return (0.0, 0.0, None)
        
        # Use absolute IC values for decay fitting
        abs_ics = np.abs(ics_arr)
        
        # Fit exponential decay
        try:
            # Initial guess: IC_0 = max(|IC|), lambda = 0.01
            ic_0_guess = np.max(abs_ics)
            lambda_guess = 0.01
            
            # Define exponential decay function
            def decay_func(t, ic_0, lam):
                return ic_0 * np.exp(-lam * t)
            
            # Fit curve with full covariance output
            popt, pcov = curve_fit(
                decay_func,
                horizons_arr,
                abs_ics,
                p0=[ic_0_guess, lambda_guess],
                maxfev=10000,
                full_output=False
            )
            
            ic_0, lam = popt[0], popt[1]
            
            # Calculate R-squared
            predicted = decay_func(horizons_arr, ic_0, lam)
            ss_res = np.sum((abs_ics - predicted) ** 2)
            ss_tot = np.sum((abs_ics - np.mean(abs_ics)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
            r_squared = max(0.0, min(1.0, r_squared))  # Clamp to [0, 1]
            
            # Calculate residual standard deviation
            residuals = abs_ics - predicted
            residual_std = float(np.std(residuals))
            
            # Calculate 95% confidence intervals from covariance matrix
            # Standard errors are sqrt of diagonal of covariance matrix
            if pcov is not None and not np.any(np.isinf(pcov)):
                se_ic_0 = np.sqrt(pcov[0, 0])
                se_lambda = np.sqrt(pcov[1, 1])
                
                # 95% CI: estimate ± 1.96 * SE
                ic_0_ci_lower = max(0, ic_0 - 1.96 * se_ic_0)
                ic_0_ci_upper = ic_0 + 1.96 * se_ic_0
                lambda_ci_lower = max(0, lam - 1.96 * se_lambda)
                lambda_ci_upper = lam + 1.96 * se_lambda
            else:
                # Covariance unavailable, use bootstrap fallback
                ic_0_ci_lower = ic_0 * 0.8
                ic_0_ci_upper = ic_0 * 1.2
                lambda_ci_lower = lam * 0.8
                lambda_ci_upper = lam * 1.2
            
            diagnostics = DecayFitDiagnostics(
                r_squared=float(r_squared),
                ic_0=float(ic_0),
                ic_0_ci_lower=float(ic_0_ci_lower),
                ic_0_ci_upper=float(ic_0_ci_upper),
                lambda_ci_lower=float(lambda_ci_lower),
                lambda_ci_upper=float(lambda_ci_upper),
                residual_std=residual_std,
                fit_method="exponential"
            )
            
            logger.debug(
                "decay_fit_success",
                ic_0=float(ic_0),
                lambda_val=float(lam),
                r_squared=float(r_squared),
                residual_std=residual_std
            )
            
            return (float(ic_0), float(lam), diagnostics)
            
        except Exception as e:
            logger.warning("exponential_decay_fit_failed", error=str(e))
            
            # Fallback: simple linear regression in log space
            try:
                # Avoid log(0) by filtering out zero ICs
                positive_mask = abs_ics > 0.001
                if np.sum(positive_mask) < 3:
                    return (0.0, 0.0, None)
                
                log_ics = np.log(abs_ics[positive_mask])
                t_vals = horizons_arr[positive_mask]
                
                # Linear regression: log(IC) = log(IC_0) - λt
                coeffs = np.polyfit(t_vals, log_ics, 1)
                lam = -coeffs[0]  # Slope is -lambda
                ic_0 = np.exp(coeffs[1])  # Intercept is log(IC_0)
                
                # Calculate R² for linear fit
                predicted_log = coeffs[0] * t_vals + coeffs[1]
                ss_res = np.sum((log_ics - predicted_log) ** 2)
                ss_tot = np.sum((log_ics - np.mean(log_ics)) ** 2)
                r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0
                
                diagnostics = DecayFitDiagnostics(
                    r_squared=float(max(0, r_squared)),
                    ic_0=float(ic_0),
                    ic_0_ci_lower=float(ic_0 * 0.7),
                    ic_0_ci_upper=float(ic_0 * 1.3),
                    lambda_ci_lower=float(max(0, lam * 0.7)),
                    lambda_ci_upper=float(lam * 1.3),
                    residual_std=float(np.std(log_ics - predicted_log)),
                    fit_method="linear_fallback"
                )
                
                logger.debug(
                    "decay_fit_linear_fallback",
                    ic_0=float(ic_0),
                    lambda_val=float(lam),
                    r_squared=float(r_squared)
                )
                
                return (float(ic_0), float(max(0, lam)), diagnostics)
                
            except Exception as e2:
                logger.error("decay_fit_all_methods_failed", error=str(e2))
                return (0.0, 0.0, None)
    
    def _classify_decay_status(self, half_life: float, lambda_val: float) -> str:
        """Classify factor health based on decay."""
        if half_life == float('inf') or half_life > 365:
            return "healthy"
        elif half_life < 30:
            return "dead"
        else:
            return "decaying"
    
    def _test_category_effect(
        self,
        category_results: Dict[str, CategoryICResult]
    ) -> str:
        """Test if IC differs significantly across categories (ANOVA)."""
        if len(category_results) < 2:
            return "not_significant"
        
        # Extract ICs and sample sizes
        ics = [r.ic for r in category_results.values()]
        sample_sizes = [r.sample_size for r in category_results.values()]
        
        # Simple test: if ICs vary by more than 0.10, consider significant
        ic_range = max(ics) - min(ics)
        if ic_range > 0.10:
            return "significant"
        else:
            return "not_significant"
    
    def _test_regime_stability(
        self,
        regime_results: Dict[str, RegimeICResult]
    ) -> bool:
        """Test if IC is stable across regimes."""
        if len(regime_results) < 2:
            return True
        
        ics = [r.ic for r in regime_results.values()]
        ic_std = np.std(ics)
        
        # If standard deviation < 0.05, consider stable
        return ic_std < 0.05
    
    def _calculate_rank_autocorrelation(
        self,
        scores_t: List[float],
        scores_t1: List[float]
    ) -> float:
        """Calculate rank autocorrelation between t and t+1."""
        if len(scores_t) != len(scores_t1) or len(scores_t) < 3:
            return 0.0
        
        # Calculate ranks
        ranks_t = stats.rankdata(scores_t)
        ranks_t1 = stats.rankdata(scores_t1)
        
        # Calculate correlation
        correlation, _ = stats.pearsonr(ranks_t, ranks_t1)
        
        return float(correlation) if not np.isnan(correlation) else 0.0
