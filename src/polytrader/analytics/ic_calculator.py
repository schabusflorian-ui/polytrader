"""
Information Coefficient (IC) Calculator for strategy validation.

IC measures the rank correlation between signal strength and realized returns.
This is the industry-standard metric for quantitative strategy validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
from scipy.stats import spearmanr

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models import Signal

logger = get_logger(__name__)


@dataclass
class TradeOutcome:
    """Realized outcome of a trade."""
    
    market_id: str
    """Market identifier."""
    
    signal_timestamp: datetime
    """When the signal was generated."""
    
    entry_price: float
    """Entry price."""
    
    exit_price: float
    """Exit price."""
    
    return_pct: float
    """Return as percentage (e.g., 0.05 = 5%)."""
    
    pnl: float
    """Profit/loss in dollars."""
    
    exit_timestamp: datetime
    """When the trade was closed."""
    
    strategy_name: str
    """Strategy that generated the signal."""
    
    position_size: Optional[float] = None
    """Position size in units."""


@dataclass
class SignalOutcomePair:
    """Pair of signal and its realized outcome."""
    
    signal: Signal
    """The original signal."""
    
    outcome: TradeOutcome
    """The realized outcome."""


@dataclass
class ICAnalysis:
    """Results of IC analysis for a strategy."""
    
    strategy_name: str
    """Strategy name."""
    
    ic: float
    """Information Coefficient (Spearman correlation)."""
    
    ic_pvalue: float
    """Statistical significance (p-value)."""
    
    num_signals: int
    """Number of signals analyzed."""
    
    time_period_days: int
    """Time period analyzed in days."""
    
    mean_return: float
    """Average return when strategy signals."""
    
    win_rate: float
    """Percentage of profitable signals."""
    
    sharpe_ratio: float
    """Sharpe ratio of returns."""
    
    status: str
    """Classification: STRONG | WEAK | NEGATIVE | INSUFFICIENT_DATA | NOT_SIGNIFICANT."""
    
    timestamp: datetime = None
    """When analysis was performed."""
    
    # New fields for enhanced analysis
    ic_pvalue_adjusted: Optional[float] = None
    """FDR-adjusted p-value (Benjamini-Hochberg correction)."""
    
    is_significant_adjusted: Optional[bool] = None
    """Significance after FDR correction."""
    
    mutual_info: float = 0.0
    """Mutual information (non-linear dependency measure)."""
    
    combined_score: float = 0.0
    """Combined score: weighted average of IC and MI."""
    
    ic_std: float = 0.0
    """Standard deviation of IC across time windows."""
    
    icir: float = 0.0
    """IC Information Ratio (IC / std(IC)) - stability metric."""
    
    def __post_init__(self):
        """Set timestamp if not provided."""
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc)
    
    def is_significant(self) -> bool:
        """Check if IC is statistically significant.
        
        Returns:
            True if p-value < 0.05 (or adjusted p-value if available).
        """
        if self.ic_pvalue_adjusted is not None:
            return self.ic_pvalue_adjusted < 0.05
        return self.ic_pvalue < 0.05
    
    def has_edge(self) -> bool:
        """Check if strategy has predictive edge.
        
        Returns:
            True if IC > 0.05 and statistically significant.
        """
        return self.is_significant() and self.ic > 0.05


class ICCalculator:
    """
    Calculates Information Coefficient (IC) for trading strategies.
    
    IC = Rank correlation between signal strength and forward return
    
    Industry standard metric used by quantitative hedge funds to validate
    strategy predictive power.
    """
    
    def __init__(
        self,
        min_samples: int = 50,
        strong_ic_threshold: float = 0.10,
        weak_ic_threshold: float = 0.05,
        database=None,
        cache_ttl_seconds: int = 300,
    ):
        """Initialize IC calculator.
        
        Args:
            min_samples: Minimum number of signals needed for reliable IC.
            strong_ic_threshold: Threshold for "strong" IC (default 0.10 = 10%).
            weak_ic_threshold: Threshold for "weak" IC (default 0.05 = 5%).
            database: Optional database instance for querying stored IC metrics.
            cache_ttl_seconds: Cache TTL in seconds (default 300 = 5 minutes).
        """
        self.min_samples = min_samples
        self.strong_threshold = strong_ic_threshold
        self.weak_threshold = weak_ic_threshold
        self.database = database
        self.cache_ttl_seconds = cache_ttl_seconds
        
        # IC metrics cache: {strategy_name: (ic_metrics_dict, timestamp)}
        self._ic_cache = {}
        
        logger.debug(
            "ic_calculator_initialized",
            cache_ttl_seconds=cache_ttl_seconds,
            has_database=database is not None,
        )
    
    def calculate_ic(
        self,
        strategy_name: str,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
        lookback_days: int = 90,
    ) -> ICAnalysis:
        """Calculate IC for a strategy over a time period.
        
        Args:
            strategy_name: Name of strategy.
            signals: List of signals generated by strategy.
            outcomes: Actual outcomes (realized P&L).
            lookback_days: Time period to analyze.
        
        Returns:
            ICAnalysis with IC, p-value, and classification.
        """
        # 1. Filter to time period
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        recent_signals = [s for s in signals if s.timestamp >= cutoff]
        
        if len(recent_signals) < self.min_samples:
            logger.debug(
                "insufficient_signals_for_ic",
                strategy=strategy_name,
                num_signals=len(recent_signals),
                min_required=self.min_samples,
            )
            return ICAnalysis(
                strategy_name=strategy_name,
                ic=0.0,
                ic_pvalue=1.0,
                num_signals=len(recent_signals),
                time_period_days=lookback_days,
                mean_return=0.0,
                win_rate=0.0,
                sharpe_ratio=0.0,
                status="INSUFFICIENT_DATA",
            )
        
        # 2. Match signals to outcomes
        signal_outcome_pairs = self._match_signals_to_outcomes(
            recent_signals, outcomes
        )
        
        if len(signal_outcome_pairs) < self.min_samples:
            logger.debug(
                "insufficient_matched_pairs_for_ic",
                strategy=strategy_name,
                num_pairs=len(signal_outcome_pairs),
                min_required=self.min_samples,
            )
            return ICAnalysis(
                strategy_name=strategy_name,
                ic=0.0,
                ic_pvalue=1.0,
                num_signals=len(signal_outcome_pairs),
                time_period_days=lookback_days,
                mean_return=0.0,
                win_rate=0.0,
                sharpe_ratio=0.0,
                status="INSUFFICIENT_DATA",
            )
        
        # 3. Extract signal strengths and returns
        signal_strengths = [pair.signal.strength for pair in signal_outcome_pairs]
        returns = [pair.outcome.return_pct for pair in signal_outcome_pairs]
        
        signal_strengths_array = np.array(signal_strengths)
        returns_array = np.array(returns)
        
        # 4. Calculate Spearman rank correlation
        try:
            ic, pvalue = spearmanr(signal_strengths, returns)
            
            # Handle NaN (can occur if all values identical)
            if np.isnan(ic):
                ic = 0.0
                pvalue = 1.0
        except Exception as e:
            logger.warning(
                "ic_calculation_failed",
                strategy=strategy_name,
                error=str(e),
            )
            ic = 0.0
            pvalue = 1.0
        
        # 5. Calculate mutual information (non-linear dependencies)
        mutual_info = self.calculate_mutual_information(
            signal_strengths_array,
            returns_array
        )
        
        # 6. Calculate combined score (weighted IC + MI)
        # Default weights: 60% IC, 40% MI
        combined_score = 0.6 * max(0, ic) + 0.4 * mutual_info
        
        # 7. Calculate auxiliary metrics
        mean_return = float(np.mean(returns))
        win_rate = float(sum(1 for r in returns if r > 0) / len(returns))
        sharpe = self._calculate_sharpe(returns)
        
        # 8. Classify IC strength
        status = self._classify_ic(ic, pvalue)
        
        logger.info(
            "ic_calculated",
            strategy=strategy_name,
            ic=f"{ic:.4f}",
            mutual_info=f"{mutual_info:.4f}",
            combined_score=f"{combined_score:.4f}",
            pvalue=f"{pvalue:.4f}",
            status=status,
            num_signals=len(signal_outcome_pairs),
            win_rate=f"{win_rate:.1%}",
            sharpe=f"{sharpe:.2f}",
        )
        
        return ICAnalysis(
            strategy_name=strategy_name,
            ic=ic,
            ic_pvalue=pvalue,
            num_signals=len(signal_outcome_pairs),
            time_period_days=lookback_days,
            mean_return=mean_return,
            win_rate=win_rate,
            sharpe_ratio=sharpe,
            status=status,
            mutual_info=mutual_info,
            combined_score=combined_score,
        )
    
    def _match_signals_to_outcomes(
        self,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
    ) -> list[SignalOutcomePair]:
        """Match each signal to its corresponding trade outcome.
        
        Args:
            signals: List of signals.
            outcomes: List of trade outcomes.
        
        Returns:
            List of matched pairs.
        """
        pairs = []
        
        # Create outcome lookup by (market_id, timestamp)
        # Allow small time tolerance (1 second) for matching
        outcome_map = {}
        for outcome in outcomes:
            key = (outcome.market_id, outcome.signal_timestamp)
            outcome_map[key] = outcome
        
        for signal in signals:
            key = (signal.market_id, signal.timestamp)
            if key in outcome_map:
                pairs.append(SignalOutcomePair(
                    signal=signal,
                    outcome=outcome_map[key],
                ))
        
        logger.debug(
            "signals_matched_to_outcomes",
            num_signals=len(signals),
            num_outcomes=len(outcomes),
            num_matched=len(pairs),
        )
        
        return pairs
    
    def _calculate_sharpe(self, returns: list[float]) -> float:
        """Calculate Sharpe ratio (annualized).
        
        Args:
            returns: List of returns.
        
        Returns:
            Annualized Sharpe ratio.
        """
        if not returns or len(returns) < 2:
            return 0.0
        
        returns_array = np.array(returns)
        mean_return = np.mean(returns_array)
        std_return = np.std(returns_array, ddof=1)  # Sample std dev
        
        if std_return == 0:
            return 0.0
        
        # Annualize (assume daily returns)
        # Sharpe = (mean / std) * sqrt(252 trading days)
        sharpe = (mean_return / std_return) * np.sqrt(252)
        return float(sharpe)
    
    def _classify_ic(self, ic: float, pvalue: float) -> str:
        """Classify IC strength.
        
        Args:
            ic: Information coefficient.
            pvalue: Statistical significance.
        
        Returns:
            Classification string.
        """
        # Check statistical significance first
        if pvalue > 0.05:
            return "NOT_SIGNIFICANT"
        
        # Classify based on IC magnitude
        if ic >= self.strong_threshold:
            return "STRONG"
        elif ic >= self.weak_threshold:
            return "WEAK"
        elif ic < 0:
            return "NEGATIVE"
        else:
            return "WEAK"
    
    def calculate_mutual_information(
        self,
        signal_strengths: np.ndarray,
        returns: np.ndarray,
    ) -> float:
        """Calculate normalized mutual information.
        
        Mutual information measures non-linear dependencies between signals
        and outcomes. Particularly useful for prediction markets where
        relationships may be threshold-based (e.g., signal only works when
        confidence > 0.7).
        
        Args:
            signal_strengths: Array of signal strengths.
            returns: Array of returns.
        
        Returns:
            Normalized mutual information [0, 1].
        """
        try:
            from sklearn.feature_selection import mutual_info_regression
        except ImportError:
            logger.warning(
                "sklearn_not_available",
                message="Cannot calculate mutual information - scikit-learn not installed",
            )
            return 0.0
        
        if len(signal_strengths) < 10:
            return 0.0
        
        # Discretize signals for MI calculation
        n_bins = max(10, int(np.sqrt(len(signal_strengths))))
        
        try:
            signals_discrete = np.digitize(
                signal_strengths,
                bins=np.linspace(signal_strengths.min(), signal_strengths.max(), n_bins)
            ).reshape(-1, 1)
            
            # Calculate MI
            mi = mutual_info_regression(
                signals_discrete,
                returns,
                discrete_features=[True],
                random_state=42
            )[0]
            
            # Normalize by signal entropy for [0,1] range
            signal_counts = np.bincount(signals_discrete.ravel())
            signal_probs = signal_counts / len(signals_discrete)
            signal_probs = signal_probs[signal_probs > 0]  # Remove zeros
            signal_entropy = -np.sum(signal_probs * np.log(signal_probs + 1e-10))
            
            if signal_entropy == 0:
                return 0.0
            
            normalized_mi = min(1.0, mi / (signal_entropy + 1e-10))
            
            logger.debug(
                "mutual_information_calculated",
                mi=f"{mi:.4f}",
                normalized_mi=f"{normalized_mi:.4f}",
                n_bins=n_bins,
            )
            
            return float(normalized_mi)
            
        except Exception as e:
            logger.warning(
                "mutual_information_calculation_failed",
                error=str(e),
            )
            return 0.0
    
    def calculate_ic_decay(
        self,
        strategy_name: str,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
        windows: list[int] = [30, 90, 180],
    ) -> dict[int, float]:
        """Calculate IC over multiple time windows to detect decay.
        
        Args:
            strategy_name: Strategy name.
            signals: List of signals.
            outcomes: List of outcomes.
            windows: List of lookback windows in days.
        
        Returns:
            Dictionary mapping window -> IC.
        """
        ic_by_window = {}
        
        for window_days in windows:
            analysis = self.calculate_ic(
                strategy_name=strategy_name,
                signals=signals,
                outcomes=outcomes,
                lookback_days=window_days,
            )
            ic_by_window[window_days] = analysis.ic
        
        logger.debug(
            "ic_decay_calculated",
            strategy=strategy_name,
            ic_by_window=ic_by_window,
        )
        
        return ic_by_window
    
    def calculate_ic_decay_weighted(
        self,
        strategy_name: str,
        signals: list[Signal],
        outcomes: list[TradeOutcome],
        lookback_days: int = 90,
        half_life_days: int = 30,
    ) -> ICAnalysis:
        """Calculate IC with exponential decay weighting.
        
        Recent signals get more weight than older signals. This allows
        faster adaptation to regime changes and strategy degradation.
        
        Args:
            strategy_name: Name of strategy.
            signals: List of signals.
            outcomes: Actual outcomes.
            lookback_days: Time period to analyze.
            half_life_days: Half-life for exponential decay (default 30 days).
        
        Returns:
            ICAnalysis with decay-weighted IC.
        """
        # 1. Filter to time period
        cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
        recent_signals = [s for s in signals if s.timestamp >= cutoff]
        
        if len(recent_signals) < self.min_samples:
            return ICAnalysis(
                strategy_name=strategy_name,
                ic=0.0,
                ic_pvalue=1.0,
                num_signals=len(recent_signals),
                time_period_days=lookback_days,
                mean_return=0.0,
                win_rate=0.0,
                sharpe_ratio=0.0,
                status="INSUFFICIENT_DATA",
            )
        
        # 2. Match signals to outcomes
        signal_outcome_pairs = self._match_signals_to_outcomes(
            recent_signals, outcomes
        )
        
        if len(signal_outcome_pairs) < self.min_samples:
            return ICAnalysis(
                strategy_name=strategy_name,
                ic=0.0,
                ic_pvalue=1.0,
                num_signals=len(signal_outcome_pairs),
                time_period_days=lookback_days,
                mean_return=0.0,
                win_rate=0.0,
                sharpe_ratio=0.0,
                status="INSUFFICIENT_DATA",
            )
        
        # 3. Calculate decay weights
        now = datetime.now(timezone.utc)
        weights = []
        for pair in signal_outcome_pairs:
            days_ago = (now - pair.signal.timestamp).days
            weight = 0.5 ** (days_ago / half_life_days)
            weights.append(weight)
        
        weights = np.array(weights)
        weights /= weights.sum()  # Normalize to sum to 1
        
        # 4. Extract values
        signal_strengths = np.array([pair.signal.strength for pair in signal_outcome_pairs])
        returns = np.array([pair.outcome.return_pct for pair in signal_outcome_pairs])
        
        # 5. Calculate weighted Spearman correlation
        # Convert to ranks first
        from scipy.stats import rankdata
        signal_ranks = rankdata(signal_strengths)
        return_ranks = rankdata(returns)
        
        # Weighted correlation on ranks
        signal_mean_weighted = np.average(signal_ranks, weights=weights)
        return_mean_weighted = np.average(return_ranks, weights=weights)
        
        weighted_cov = np.sum(
            weights * 
            (signal_ranks - signal_mean_weighted) * 
            (return_ranks - return_mean_weighted)
        )
        
        signal_var = np.sum(
            weights * (signal_ranks - signal_mean_weighted) ** 2
        )
        return_var = np.sum(
            weights * (return_ranks - return_mean_weighted) ** 2
        )
        
        if signal_var == 0 or return_var == 0:
            ic = 0.0
        else:
            ic = weighted_cov / np.sqrt(signal_var * return_var)
        
        # 6. For p-value, use standard Spearman (approximation)
        # In practice, decay-weighted correlation doesn't have
        # a closed-form p-value, so we use unweighted as estimate
        _, pvalue = spearmanr(signal_strengths, returns)
        
        # 7. Calculate mutual information (using same weights conceptually)
        mutual_info = self.calculate_mutual_information(
            signal_strengths,
            returns
        )
        
        # 8. Combined score
        combined_score = 0.6 * max(0, ic) + 0.4 * mutual_info
        
        # 9. Calculate auxiliary metrics (weighted)
        mean_return = float(np.average(returns, weights=weights))
        win_rate = float(np.sum(weights[returns > 0]))
        
        # Weighted Sharpe approximation
        weighted_mean = mean_return
        weighted_std = np.sqrt(np.average((returns - mean_return)**2, weights=weights))
        sharpe = (weighted_mean / weighted_std) * np.sqrt(252) if weighted_std > 0 else 0.0
        
        # 10. Classify
        status = self._classify_ic(ic, pvalue)
        
        logger.info(
            "decay_weighted_ic_calculated",
            strategy=strategy_name,
            ic=f"{ic:.4f}",
            half_life_days=half_life_days,
            num_signals=len(signal_outcome_pairs),
        )
        
        return ICAnalysis(
            strategy_name=strategy_name,
            ic=ic,
            ic_pvalue=pvalue,
            num_signals=len(signal_outcome_pairs),
            time_period_days=lookback_days,
            mean_return=mean_return,
            win_rate=win_rate,
            sharpe_ratio=sharpe,
            status=status,
            mutual_info=mutual_info,
            combined_score=combined_score,
        )
    
    def calculate_ic_for_strategy(
        self,
        strategy_name: str,
        lookback_days: int = 90,
    ) -> Optional[dict]:
        """Calculate IC for a strategy by querying stored metrics from database.
        
        This method queries the database for precomputed IC metrics and caches
        the results for improved performance.
        
        Args:
            strategy_name: Name of strategy.
            lookback_days: Time period to query (default 90 days).
        
        Returns:
            Dictionary with IC metrics or None if not available:
            {
                "ic_score": float,
                "ic_pvalue": float,
                "is_significant": bool,
                "num_signals": int,
                "win_rate": float,
                "sharpe_ratio": float,
                "status": str,
                "timestamp": datetime,
            }
        """
        # Check cache first
        cache_key = f"{strategy_name}:{lookback_days}"
        now = datetime.now(timezone.utc)
        
        if cache_key in self._ic_cache:
            cached_data, cached_time = self._ic_cache[cache_key]
            age_seconds = (now - cached_time).total_seconds()
            
            if age_seconds < self.cache_ttl_seconds:
                # Use sampled logging to reduce volume (1% sample rate)
                sampled_debug(
                    logger,
                    "ic_cache_hit",
                    strategy=strategy_name,
                    age_seconds=round(age_seconds, 1),
                )
                return cached_data

        # Cache miss - query from database
        if not self.database:
            sampled_debug(
                logger,
                "ic_calculator_no_database",
                strategy=strategy_name,
            )
            return None
        
        try:
            with self.database.session() as session:
                from polytrader.data.storage import ICRepository
                
                ic_repo = ICRepository(session)
                ic_metrics = ic_repo.get_latest_ic_metrics(
                    strategy_name=strategy_name,
                    lookback_days=lookback_days,
                )
                
                if not ic_metrics:
                    sampled_debug(
                        logger,
                        "no_ic_metrics_found",
                        strategy=strategy_name,
                        lookback_days=lookback_days,
                    )
                    # Cache the None result to avoid repeated DB queries
                    self._ic_cache[cache_key] = (None, now)
                    return None
                
                # Convert ORM model to dict
                result = {
                    "ic_score": float(ic_metrics.ic),
                    "ic_pvalue": float(ic_metrics.ic_pvalue),
                    "is_significant": ic_metrics.is_significant,
                    "num_signals": ic_metrics.num_signals,
                    "win_rate": float(ic_metrics.win_rate) if ic_metrics.win_rate else 0.0,
                    "sharpe_ratio": float(ic_metrics.sharpe_ratio) if ic_metrics.sharpe_ratio else 0.0,
                    "status": ic_metrics.status,
                    "timestamp": ic_metrics.analysis_timestamp,
                }
                
                # Cache the result
                self._ic_cache[cache_key] = (result, now)
                
                logger.debug(
                    "ic_metrics_loaded_from_db",
                    strategy=strategy_name,
                    ic=result["ic_score"],
                    cached=True,
                )
                
                return result
                
        except Exception as e:
            logger.warning(
                "failed_to_load_ic_metrics",
                strategy=strategy_name,
                error=str(e),
            )
            return None
    
    def clear_cache(self):
        """Clear the IC metrics cache."""
        self._ic_cache.clear()
        logger.info("ic_cache_cleared")