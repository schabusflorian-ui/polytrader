"""
Dynamic Strategy Selector - Auto-enable/disable strategies based on IC.

Automatically manages which strategies should be active based on their
predictive power (IC), performance metrics, and sample size.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.analytics.ic_calculator import ICCalculator, ICAnalysis, Signal, TradeOutcome
from polytrader.analytics.category_config import get_category_config, CategoryICConfig

logger = get_logger(__name__)


@dataclass
class StrategyStatus:
    """Status and metrics for a strategy."""
    
    strategy_name: str
    """Strategy name."""
    
    status: str
    """Status: ACTIVE | PROBATION | DISABLED."""
    
    reasons: list[str] = field(default_factory=list)
    """Reasons for current status."""
    
    ic: float = 0.0
    """Current IC (90-day)."""
    
    sharpe: float = 0.0
    """Sharpe ratio."""
    
    win_rate: float = 0.0
    """Win rate."""
    
    num_trades: int = 0
    """Number of trades."""
    
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When status was last updated."""
    
    def is_active(self) -> bool:
        """Check if strategy is active.
        
        Returns:
            True if status is ACTIVE.
        """
        return self.status == "ACTIVE"
    
    def is_disabled(self) -> bool:
        """Check if strategy is disabled.
        
        Returns:
            True if status is DISABLED.
        """
        return self.status == "DISABLED"


class DynamicStrategySelector:
    """
    Automatically enables/disables strategies based on IC analysis.
    
    Decision criteria:
    - IC >= min_ic (default 0.05)
    - Sharpe >= min_sharpe (default 0.5)
    - Win rate >= min_win_rate (default 0.48)
    - Minimum sample size met (default 50 trades)
    
    States:
    - ACTIVE: Strategy meets all criteria
    - PROBATION: Insufficient data (<50 trades)
    - DISABLED: Strategy fails criteria
    """
    
    def __init__(
        self,
        ic_calculator: ICCalculator,
        min_ic: float = 0.05,
        min_sharpe: float = 0.5,
        min_win_rate: float = 0.48,
        min_sample_size: int = 50,
        probation_days: int = 30,
        min_icir: float = 0.40,
        use_combined_score: bool = False,
        min_combined_score: float = 0.04,
        use_category_specific: bool = False,
    ):
        """Initialize dynamic strategy selector.
        
        Args:
            ic_calculator: IC calculator instance.
            min_ic: Minimum IC to remain active (default 0.05).
            min_sharpe: Minimum Sharpe ratio (default 0.5).
            min_win_rate: Minimum win rate (default 0.48).
            min_sample_size: Minimum trades needed (default 50).
            probation_days: Days to wait before enabling new strategies.
            min_icir: Minimum IC Information Ratio (default 0.40).
            use_combined_score: Use combined IC + MI score instead of IC alone.
            min_combined_score: Minimum combined score (default 0.04).
            use_category_specific: Use category-specific thresholds.
        """
        self.ic_calc = ic_calculator
        self.min_ic = min_ic
        self.min_sharpe = min_sharpe
        self.min_win_rate = min_win_rate
        self.min_sample_size = min_sample_size
        self.probation_days = probation_days
        self.min_icir = min_icir
        self.use_combined_score = use_combined_score
        self.min_combined_score = min_combined_score
        self.use_category_specific = use_category_specific
        
        self._strategy_status: dict[str, StrategyStatus] = {}
    
    def evaluate_strategy(
        self,
        strategy_name: str,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
        lookback_days: int = 90,
    ) -> StrategyStatus:
        """Evaluate if a strategy should be active.
        
        Args:
            strategy_name: Strategy name.
            signals: List of signals.
            outcomes: List of outcomes.
            lookback_days: Lookback period for evaluation.
        
        Returns:
            StrategyStatus with decision.
        """
        # Calculate IC
        ic_analysis = self.ic_calc.calculate_ic(
            strategy_name=strategy_name,
            signals=signals,
            outcomes=outcomes,
            lookback_days=lookback_days,
        )
        
        # Decision logic
        reasons = []
        
        # Check if sufficient data
        if ic_analysis.status == "INSUFFICIENT_DATA":
            logger.debug(
                "strategy_insufficient_data",
                strategy=strategy_name,
                num_signals=ic_analysis.num_signals,
                min_required=self.min_sample_size,
            )
            return StrategyStatus(
                strategy_name=strategy_name,
                status="PROBATION",
                reasons=[f"Insufficient data - needs {self.min_sample_size}+ trades (has {ic_analysis.num_signals})"],
                ic=ic_analysis.ic,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
                num_trades=ic_analysis.num_signals,
            )
        
        # Check IC
        if ic_analysis.ic < self.min_ic:
            reasons.append(f"IC too low: {ic_analysis.ic:.3f} < {self.min_ic:.3f}")
        
        if ic_analysis.status == "NEGATIVE":
            reasons.append(f"Negative IC: {ic_analysis.ic:.3f} (predicting wrong direction!)")
        
        if ic_analysis.status == "NOT_SIGNIFICANT":
            reasons.append(f"IC not statistically significant (p={ic_analysis.ic_pvalue:.3f})")
        
        # Check performance metrics
        if ic_analysis.sharpe_ratio < self.min_sharpe:
            reasons.append(f"Sharpe too low: {ic_analysis.sharpe_ratio:.2f} < {self.min_sharpe:.2f}")
        
        if ic_analysis.win_rate < self.min_win_rate:
            reasons.append(f"Win rate too low: {ic_analysis.win_rate:.1%} < {self.min_win_rate:.1%}")
        
        # Make decision
        if reasons:
            status = "DISABLED"
            logger.warning(
                "strategy_disabled",
                strategy=strategy_name,
                reasons=reasons,
                ic=ic_analysis.ic,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
            )
        else:
            status = "ACTIVE"
            logger.info(
                "strategy_active",
                strategy=strategy_name,
                ic=ic_analysis.ic,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
            )
        
        return StrategyStatus(
            strategy_name=strategy_name,
            status=status,
            reasons=reasons,
            ic=ic_analysis.ic,
            sharpe=ic_analysis.sharpe_ratio,
            win_rate=ic_analysis.win_rate,
            num_trades=ic_analysis.num_signals,
        )
    
    def update_all_strategies(
        self,
        signals_by_strategy: dict[str, list[Signal]],
        outcomes_by_strategy: dict[str, list[TradeOutcome]],
        lookback_days: int = 90,
        use_fdr_correction: bool = True,
    ) -> dict[str, StrategyStatus]:
        """Evaluate all strategies and update their status.
        
        Args:
            signals_by_strategy: Signals grouped by strategy.
            outcomes_by_strategy: Outcomes grouped by strategy.
            lookback_days: Lookback period.
            use_fdr_correction: Apply Benjamini-Hochberg FDR correction.
        
        Returns:
            Dictionary mapping strategy_name -> StrategyStatus.
        """
        # First, calculate IC for all strategies
        ic_analyses = {}
        for strategy_name in signals_by_strategy.keys():
            signals = signals_by_strategy[strategy_name]
            outcomes = outcomes_by_strategy.get(strategy_name, [])
            
            ic_analysis = self.ic_calc.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=lookback_days,
            )
            ic_analyses[strategy_name] = ic_analysis
        
        # Apply multiple testing correction (FDR)
        if use_fdr_correction and len(ic_analyses) > 1:
            ic_analyses = self._apply_fdr_correction(ic_analyses)
        
        # Now evaluate each strategy with corrected p-values
        results = {}
        for strategy_name, ic_analysis in ic_analyses.items():
            # Get market category if available
            # (signals_by_strategy could have category info, but for now use default)
            market_category = "default"
            
            status = self._evaluate_from_ic_analysis(
                strategy_name=strategy_name,
                ic_analysis=ic_analysis,
                market_category=market_category,
            )
            
            results[strategy_name] = status
            self._strategy_status[strategy_name] = status
        
        return results
    
    def _apply_fdr_correction(
        self,
        ic_analyses: dict[str, ICAnalysis],
    ) -> dict[str, ICAnalysis]:
        """Apply Benjamini-Hochberg FDR correction for multiple testing.
        
        Args:
            ic_analyses: Dictionary of IC analyses.
        
        Returns:
            IC analyses with adjusted p-values.
        """
        try:
            from statsmodels.stats.multitest import multipletests
        except ImportError:
            logger.warning(
                "statsmodels_not_available",
                message="Cannot apply FDR correction - statsmodels not installed",
            )
            return ic_analyses
        
        # Extract p-values (only for strategies with sufficient data)
        strategy_names = []
        pvalues = []
        
        for strategy_name, ic_analysis in ic_analyses.items():
            if ic_analysis.status != "INSUFFICIENT_DATA":
                strategy_names.append(strategy_name)
                pvalues.append(ic_analysis.ic_pvalue)
        
        if len(pvalues) < 2:
            # No correction needed for single test
            return ic_analyses
        
        # Apply Benjamini-Hochberg FDR correction
        reject, pvals_adjusted, _, _ = multipletests(
            pvalues,
            alpha=0.05,
            method='fdr_bh'
        )
        
        # Update IC analyses with adjusted p-values
        for i, strategy_name in enumerate(strategy_names):
            ic_analyses[strategy_name].ic_pvalue_adjusted = pvals_adjusted[i]
            ic_analyses[strategy_name].is_significant_adjusted = reject[i]
        
        logger.info(
            "fdr_correction_applied",
            num_strategies=len(strategy_names),
            num_significant_before=sum(1 for ic in ic_analyses.values() if ic.ic_pvalue < 0.05),
            num_significant_after=sum(1 for r in reject if r),
        )
        
        return ic_analyses
    
    def _evaluate_from_ic_analysis(
        self,
        strategy_name: str,
        ic_analysis: ICAnalysis,
        market_category: str = "default",
    ) -> StrategyStatus:
        """Evaluate strategy from IC analysis.
        
        Args:
            strategy_name: Strategy name.
            ic_analysis: IC analysis results.
            market_category: Market category for category-specific thresholds.
        
        Returns:
            StrategyStatus.
        """
        reasons = []
        
        # Get thresholds (category-specific or global)
        if self.use_category_specific:
            cat_config = get_category_config(market_category)
            min_ic = cat_config.min_ic
            min_icir = cat_config.min_icir
            min_sharpe = cat_config.min_sharpe
            min_win_rate = cat_config.min_win_rate
            min_combined_score = cat_config.min_combined_score
            logger.debug(
                "using_category_specific_thresholds",
                category=market_category,
                min_ic=min_ic,
                min_icir=min_icir,
            )
        else:
            min_ic = self.min_ic
            min_icir = self.min_icir
            min_sharpe = self.min_sharpe
            min_win_rate = self.min_win_rate
            min_combined_score = self.min_combined_score
        
        # Check if sufficient data
        if ic_analysis.status == "INSUFFICIENT_DATA":
            return StrategyStatus(
                strategy_name=strategy_name,
                status="PROBATION",
                reasons=[f"Insufficient data - needs {self.min_sample_size}+ trades (has {ic_analysis.num_signals})"],
                ic=ic_analysis.ic,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
                num_trades=ic_analysis.num_signals,
            )
        
        # Check IC or combined score
        if self.use_combined_score and ic_analysis.combined_score > 0:
            if ic_analysis.combined_score < min_combined_score:
                reasons.append(f"Combined score too low: {ic_analysis.combined_score:.3f} < {min_combined_score:.3f} ({market_category})")
        else:
            if ic_analysis.ic < min_ic:
                reasons.append(f"IC too low: {ic_analysis.ic:.3f} < {min_ic:.3f} ({market_category})")
        
        if ic_analysis.status == "NEGATIVE":
            reasons.append(f"Negative IC: {ic_analysis.ic:.3f} (predicting wrong direction!)")
        
        # Check ICIR (IC stability)
        if ic_analysis.icir > 0 and ic_analysis.icir < min_icir:
            reasons.append(f"ICIR too low: {ic_analysis.icir:.2f} < {min_icir:.2f} (unstable IC, {market_category})")
        
        # Use adjusted p-value if available
        if ic_analysis.ic_pvalue_adjusted is not None:
            if not ic_analysis.is_significant_adjusted:
                reasons.append(f"IC not significant after FDR correction (p_adj={ic_analysis.ic_pvalue_adjusted:.3f})")
        elif ic_analysis.status == "NOT_SIGNIFICANT":
            reasons.append(f"IC not statistically significant (p={ic_analysis.ic_pvalue:.3f})")
        
        # Check performance metrics
        if ic_analysis.sharpe_ratio < min_sharpe:
            reasons.append(f"Sharpe too low: {ic_analysis.sharpe_ratio:.2f} < {min_sharpe:.2f} ({market_category})")
        
        if ic_analysis.win_rate < min_win_rate:
            reasons.append(f"Win rate too low: {ic_analysis.win_rate:.1%} < {min_win_rate:.1%} ({market_category})")
        
        # Make decision
        if reasons:
            status = "DISABLED"
            logger.warning(
                "strategy_disabled",
                strategy=strategy_name,
                category=market_category,
                reasons=reasons,
                ic=ic_analysis.ic,
                icir=ic_analysis.icir,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
            )
        else:
            status = "ACTIVE"
            logger.info(
                "strategy_active",
                strategy=strategy_name,
                category=market_category,
                ic=ic_analysis.ic,
                icir=ic_analysis.icir,
                sharpe=ic_analysis.sharpe_ratio,
                win_rate=ic_analysis.win_rate,
            )
        
        return StrategyStatus(
            strategy_name=strategy_name,
            status=status,
            reasons=reasons,
            ic=ic_analysis.ic,
            sharpe=ic_analysis.sharpe_ratio,
            win_rate=ic_analysis.win_rate,
            num_trades=ic_analysis.num_signals,
        )
    
    def get_active_strategies(self) -> list[str]:
        """Get list of currently active strategies.
        
        Returns:
            List of active strategy names.
        """
        return [
            name for name, status in self._strategy_status.items()
            if status.is_active()
        ]
    
    def get_disabled_strategies(self) -> list[str]:
        """Get list of currently disabled strategies.
        
        Returns:
            List of disabled strategy names.
        """
        return [
            name for name, status in self._strategy_status.items()
            if status.is_disabled()
        ]
    
    def get_strategy_status(self, strategy_name: str) -> Optional[StrategyStatus]:
        """Get status for a specific strategy.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            StrategyStatus or None if not found.
        """
        return self._strategy_status.get(strategy_name)
    
    def is_strategy_active(self, strategy_name: str) -> bool:
        """Check if a strategy is active.
        
        Args:
            strategy_name: Strategy name.
        
        Returns:
            True if active, False otherwise.
        """
        status = self.get_strategy_status(strategy_name)
        return status is not None and status.is_active()
    
    def generate_status_report(self) -> str:
        """Generate human-readable status report.
        
        Returns:
            Status report string.
        """
        if not self._strategy_status:
            return "No strategies evaluated yet."
        
        lines = ["=" * 80]
        lines.append("STRATEGY STATUS REPORT")
        lines.append("=" * 80)
        lines.append("")
        
        # Group by status
        active = []
        probation = []
        disabled = []
        
        for name, status in self._strategy_status.items():
            if status.status == "ACTIVE":
                active.append((name, status))
            elif status.status == "PROBATION":
                probation.append((name, status))
            else:
                disabled.append((name, status))
        
        # Active strategies
        lines.append(f"ACTIVE STRATEGIES ({len(active)}):")
        lines.append("")
        for name, status in sorted(active, key=lambda x: x[1].ic, reverse=True):
            lines.append(f"  ✓ {name}")
            lines.append(f"    IC: {status.ic:.3f} | Sharpe: {status.sharpe:.2f} | Win Rate: {status.win_rate:.1%} | Trades: {status.num_trades}")
            lines.append("")
        
        # Probation strategies
        if probation:
            lines.append(f"PROBATION ({len(probation)}):")
            lines.append("")
            for name, status in probation:
                lines.append(f"  ⏳ {name}")
                lines.append(f"    {status.reasons[0] if status.reasons else 'Insufficient data'}")
                lines.append("")
        
        # Disabled strategies
        if disabled:
            lines.append(f"DISABLED STRATEGIES ({len(disabled)}):")
            lines.append("")
            for name, status in disabled:
                lines.append(f"  ❌ {name}")
                lines.append(f"    IC: {status.ic:.3f} | Sharpe: {status.sharpe:.2f} | Win Rate: {status.win_rate:.1%}")
                for reason in status.reasons:
                    lines.append(f"    - {reason}")
                lines.append("")
        
        return "\n".join(lines)
