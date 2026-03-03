"""
Correlation and variance estimation for Kelly bet sizing.

Estimates pairwise correlations using:
- Price-based Pearson correlation from OHLCV data
- Category/keyword-based priors (when price data is insufficient)
- Regime-dependent adjustments (volatile/crisis shift toward +1.0)

Used by KellyBettingEngine (tier 3 fallback) and CorrelationMonitorService
(batch path via estimate_correlation_matrix_from_prices).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
import math

import numpy as np
from scipy import stats

from polytrader.core.logging import get_logger, sampled_debug
from polytrader.core.models_polymarket import Market
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

logger = get_logger(__name__)


class CorrelationEstimator:
    """Estimate correlation matrix and variance for active bets.
    
    Handles correlation estimation using:
    - Price-based correlation from OHLCV data (Agent 11)
    - Category-based priors
    - Time-based decay
    - Historical correlation data
    - Market overlap detection
    """

    def __init__(self, config: KellyConfig, database=None):
        """Initialize estimator.
        
        Args:
            config: Kelly configuration.
            database: Optional database instance for price queries.
        """
        self.config = config
        self.database = database
        self._correlation_cache: dict[tuple[str, str], tuple[float, datetime]] = {}
        """Cache of correlation estimates with timestamps."""
        self._return_history: dict[str, list[float]] = defaultdict(list)
        """Historical returns by bet_id for dynamic correlation updates."""
        self._regime: str = "calm"  # Current market regime: calm, volatile, crisis
        self.category_defaults = CategoryCorrelationDefaults()

    def estimate_correlation_matrix(
        self, active_bets: list[ActiveBet], markets: dict[str, Market]
    ) -> CorrelationMatrix:
        """Estimate correlation matrix for active bets.

        This is the engine's fallback path (tier 3) when the monitor cache
        is unavailable. Computes pairwise correlations from OHLCV prices
        with category defaults as fallback.

        Args:
            active_bets: List of active bets.
            markets: Dictionary of market_id -> Market.

        Returns:
            Correlation matrix for all active bets.
        """
        if not active_bets:
            return CorrelationMatrix(
                bet_ids=[],
                matrix=np.array([]).reshape(0, 0),
                last_updated=datetime.now(timezone.utc),
                decay_factor=self.config.correlation_decay_rate,
            )

        # Automatic regime detection from accumulated return history
        if len(self._return_history) > 0:
            all_returns = []
            for bet_id, returns in self._return_history.items():
                all_returns.extend(returns[-50:])
            if len(all_returns) >= 50:
                self.update_regime_automatically(np.array(all_returns))

        bet_ids = [bet.bet_id for bet in active_bets]
        n = len(bet_ids)
        corr_matrix = np.eye(n)

        for i, bet1 in enumerate(active_bets):
            for j, bet2 in enumerate(active_bets):
                if i < j:
                    correlation = self._estimate_pairwise_correlation(
                        bet1, bet2, markets
                    )
                    corr_matrix[i, j] = correlation
                    corr_matrix[j, i] = correlation

        corr_matrix = self._apply_regime_adjustments(corr_matrix)

        return CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=corr_matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=self.config.correlation_decay_rate,
        )

    def estimate_correlation_matrix_from_prices(
        self,
        bet_ids: list[str],
        prices_by_market: dict[str, list[tuple[datetime, Decimal]]],
        markets: dict[str, Market],
    ) -> CorrelationMatrix:
        """Estimate correlation matrix from preloaded price data.

        Batch-computation path used by CorrelationMonitorService.
        Unlike estimate_correlation_matrix(), this method:
        - Does NOT query the DB for cached correlations (avoids ID mismatch)
        - Does NOT query the DB for per-pair OHLCV data (batch-loaded upfront)
        - Computes all pairwise correlations in-memory from preloaded prices

        Args:
            bet_ids: List of market IDs (must match keys in prices_by_market).
            prices_by_market: Dict mapping market_id -> list of (timestamp, price)
                tuples, as returned by OHLCVBarRepository.get_recent_prices_for_markets().
            markets: Dict mapping market_id -> Market (for category fallback).

        Returns:
            CorrelationMatrix for all bet_ids.
        """
        if not bet_ids:
            return CorrelationMatrix(
                bet_ids=[],
                matrix=np.array([]).reshape(0, 0),
                last_updated=datetime.now(timezone.utc),
                decay_factor=self.config.correlation_decay_rate,
            )

        n = len(bet_ids)
        corr_matrix = np.eye(n)

        for i in range(n):
            for j in range(i + 1, n):
                market1_id = bet_ids[i]
                market2_id = bet_ids[j]

                prices1 = prices_by_market.get(market1_id, [])
                prices2 = prices_by_market.get(market2_id, [])

                correlation = 0.0  # Default: uncorrelated

                # Try price-based correlation from preloaded data
                if prices1 and prices2:
                    result = self._compute_aligned_correlation(prices1, prices2)
                    if result is not None:
                        correlation = result[0]  # (corr, n_obs, p_value)

                # Fall back to category defaults if no price correlation
                if correlation == 0.0:
                    market1 = markets.get(market1_id)
                    market2 = markets.get(market2_id)
                    if market1 and market2:
                        correlation = self.category_defaults.estimate_correlation(
                            market1, market2
                        )

                corr_matrix[i, j] = correlation
                corr_matrix[j, i] = correlation

        # Apply regime-dependent adjustments
        corr_matrix = self._apply_regime_adjustments(corr_matrix)

        logger.info(
            "batch_correlation_matrix_computed",
            num_markets=n,
            num_pairs=n * (n - 1) // 2,
            markets_with_prices=sum(1 for mid in bet_ids if prices_by_market.get(mid)),
        )

        return CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=corr_matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=self.config.correlation_decay_rate,
        )

    def update_correlations_from_returns(
        self,
        bet_returns: dict[str, list[float]],
        window: int = 100,
        min_samples: int = 10,
    ) -> CorrelationMatrix:
        """Update correlations from realized returns.
        
        Uses historical return data to calculate empirical correlations.
        More accurate than heuristics but requires sufficient data.
        
        Args:
            bet_returns: Dictionary of bet_id -> list of returns.
            window: Maximum window size for correlation calculation.
            min_samples: Minimum samples needed for reliable correlation.
        
        Returns:
            Updated correlation matrix.
        """
        # Update return history
        for bet_id, returns in bet_returns.items():
            self._return_history[bet_id].extend(returns)
            # Keep only recent returns (rolling window)
            if len(self._return_history[bet_id]) > window:
                self._return_history[bet_id] = self._return_history[bet_id][-window:]
        
        # Get all bet IDs with sufficient data
        bet_ids = [
            bet_id
            for bet_id, returns in self._return_history.items()
            if len(returns) >= min_samples
        ]
        
        if len(bet_ids) < 2:
            # Not enough data, return empty matrix
            return CorrelationMatrix(
                bet_ids=[],
                matrix=np.array([]),
                last_updated=datetime.now(timezone.utc),
                decay_factor=self.config.correlation_decay_rate,
            )
        
        n = len(bet_ids)
        corr_matrix = np.eye(n)
        
        # Calculate pairwise correlations from returns
        for i, bet_id1 in enumerate(bet_ids):
            for j, bet_id2 in enumerate(bet_ids):
                if i == j:
                    continue
                
                if i < j:
                    returns1 = np.array(self._return_history[bet_id1])
                    returns2 = np.array(self._return_history[bet_id2])
                    
                    # Align lengths (use minimum)
                    min_len = min(len(returns1), len(returns2))
                    if min_len < min_samples:
                        correlation = 0.0  # Default to uncorrelated
                    else:
                        returns1_aligned = returns1[-min_len:]
                        returns2_aligned = returns2[-min_len:]
                        
                        # Calculate Pearson correlation
                        if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
                            correlation = float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
                            # Handle NaN
                            if np.isnan(correlation):
                                correlation = 0.0
                        else:
                            correlation = 0.0
                    
                    corr_matrix[i, j] = correlation
                    corr_matrix[j, i] = correlation
        
        # Apply regime adjustments
        corr_matrix = self._apply_regime_adjustments(corr_matrix)
        
        logger.info(
            "correlations_updated_from_returns",
            num_bets=len(bet_ids),
            window=window,
            min_samples=min_samples,
        )
        
        return CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=corr_matrix,
            last_updated=datetime.now(timezone.utc),
            decay_factor=self.config.correlation_decay_rate,
        )
    
    def set_regime(self, regime: str) -> None:
        """Set current market regime.
        
        Regimes affect correlation estimates:
        - calm: Normal correlations
        - volatile: Increased correlations (markets move together)
        - crisis: Very high correlations (everything correlated)
        
        Args:
            regime: Market regime ("calm", "volatile", "crisis").
        """
        valid_regimes = {"calm", "volatile", "crisis"}
        if regime not in valid_regimes:
            logger.warning(
                "invalid_regime",
                regime=regime,
                valid_regimes=valid_regimes,
            )
            return
        
        self._regime = regime
        logger.info("regime_set", regime=regime)

    def prune_stale_return_history(self, active_bet_ids: set[str]) -> int:
        """Remove return history for closed bets to prevent memory accumulation.

        The _return_history dict accumulates entries for all bets ever processed.
        While each entry is bounded (100 returns max), the number of keys grows
        unbounded. This method removes entries for bets that are no longer active.

        Args:
            active_bet_ids: Set of currently active bet IDs to keep.

        Returns:
            Number of stale entries removed.
        """
        stale_keys = set(self._return_history.keys()) - active_bet_ids
        for key in stale_keys:
            del self._return_history[key]

        if stale_keys:
            logger.debug(
                "correlation_history_pruned",
                removed_count=len(stale_keys),
                remaining_count=len(self._return_history),
            )

        return len(stale_keys)

    def _apply_regime_adjustments(self, corr_matrix: np.ndarray) -> np.ndarray:
        """Apply regime-dependent adjustments to correlation matrix.

        In volatile/crisis regimes, correlations shift toward +1.0 as
        markets move together more (empirical: Longin & Solnik 2001).

        The shift factor controls what fraction of the gap to +1.0 is closed:
        - Volatile: 20% shift toward +1.0
        - Crisis: 50% shift toward +1.0

        Example (crisis): corr=-0.3 → -0.3 + 0.5*(1.0-(-0.3)) = +0.35
        Diversification benefit disappears in crisis — correct behavior.

        Args:
            corr_matrix: Base correlation matrix.

        Returns:
            Adjusted correlation matrix.
        """
        if self._regime != "calm":
            mask = ~np.eye(len(corr_matrix), dtype=bool)

            if self._regime == "volatile":
                # 20% shift toward +1.0
                corr_matrix[mask] = corr_matrix[mask] + 0.2 * (1.0 - corr_matrix[mask])
            elif self._regime == "crisis":
                # 50% shift toward +1.0
                corr_matrix[mask] = corr_matrix[mask] + 0.5 * (1.0 - corr_matrix[mask])

            corr_matrix = np.clip(corr_matrix, -1.0, 1.0)

        # PSD is not guaranteed after pairwise assembly (mixed price-based
        # and category defaults) or regime shifts.  Always enforce it.
        corr_matrix = self._ensure_psd(corr_matrix)
        return corr_matrix

    @staticmethod
    def _ensure_psd(corr_matrix: np.ndarray, epsilon: float = 1e-8) -> np.ndarray:
        """Ensure correlation matrix is positive semi-definite.

        After regime adjustments and mixed fallbacks (some price-based, some
        category defaults), PSD is not guaranteed. This applies eigenvalue
        clamping: any eigenvalue < epsilon is set to epsilon, then the matrix
        is reconstructed and re-normalized to have unit diagonal.

        Args:
            corr_matrix: Correlation matrix (may not be PSD).
            epsilon: Minimum eigenvalue threshold.

        Returns:
            Nearest PSD correlation matrix.
        """
        if corr_matrix.size == 0:
            return corr_matrix

        # Check PSD via Cholesky — fast path for already-valid matrices
        try:
            np.linalg.cholesky(corr_matrix)
            return corr_matrix
        except np.linalg.LinAlgError:
            pass

        # Eigenvalue clamping
        eigenvalues, eigenvectors = np.linalg.eigh(corr_matrix)
        eigenvalues = np.maximum(eigenvalues, epsilon)
        corr_matrix = eigenvectors @ np.diag(eigenvalues) @ eigenvectors.T

        # Re-normalize diagonal to 1.0 (eigenvalue clamping can shift it)
        d = np.sqrt(np.diag(corr_matrix))
        corr_matrix = corr_matrix / np.outer(d, d)

        # Ensure exact unit diagonal (avoid floating point drift)
        np.fill_diagonal(corr_matrix, 1.0)

        logger.debug(
            "correlation_matrix_psd_fixed",
            original_min_eigenvalue=float(min(eigenvalues)),
        )

        return corr_matrix

    def estimate_variance(
        self, bet: ActiveBet, entry_price: Optional[Decimal] = None
    ) -> float:
        """Estimate variance of bet returns.
        
        For binary bets, variance depends on the probability and entry price.
        Variance = p * (1-p) for a binary outcome.
        
        Args:
            bet: Active bet.
            entry_price: Entry price (uses bet.entry_price if None).
        
        Returns:
            Variance estimate.
        """
        price = float(entry_price or bet.entry_price)
        prob = bet.calibrated_probability
        
        # For binary bets, variance of return is:
        # Var(R) = p * (1-p) * (payoff_if_win)^2 + (1-p) * p * (loss_if_lose)^2
        # Simplified: Var(R) ≈ p * (1-p) for normalized returns
        
        # More accurate: variance depends on the payout structure
        # If we win: return = (1/price - 1) = (1-price)/price
        # If we lose: return = -1
        
        win_return = (1.0 - price) / price if price > 0 else 0.0
        loss_return = -1.0
        
        expected_return = prob * win_return + (1 - prob) * loss_return
        variance = prob * (win_return - expected_return) ** 2 + (1 - prob) * (
            loss_return - expected_return
        ) ** 2
        
        return max(0.0, variance)

    def estimate_variance_vector(
        self, active_bets: list[ActiveBet]
    ) -> np.ndarray:
        """Estimate variance vector for all active bets.
        
        Args:
            active_bets: List of active bets.
        
        Returns:
            Variance vector (one per bet).
        """
        return np.array([self.estimate_variance(bet) for bet in active_bets])

    def compute_price_correlation(
        self,
        market1_id: str,
        market2_id: str,
        market1: Market,
        market2: Market,
    ) -> Optional[float]:
        """Compute correlation from actual price data (Agent 11).

        Fetches OHLCV data, aligns by common timestamps, and computes
        Pearson correlation with p-value significance check.
        Returns None if insufficient aligned data or not significant.

        Args:
            market1_id: First market ID.
            market2_id: Second market ID.
            market1: First market object (for fallback).
            market2: Second market object (for fallback).

        Returns:
            Correlation coefficient or None if insufficient data.
        """
        if not self.config.use_price_based_correlation or not self.database:
            return None

        try:
            from polytrader.data.storage import OHLCVBarRepository

            with self.database.session() as session:
                repo = OHLCVBarRepository(session)

                # Fetch price data
                prices_by_market = repo.get_recent_prices_for_markets(
                    market_ids=[market1_id, market2_id],
                    hours=self.config.correlation_lookback_hours,
                    timeframe="5m",
                )

                prices1 = prices_by_market.get(market1_id, [])
                prices2 = prices_by_market.get(market2_id, [])

                if not prices1 or not prices2:
                    return None

                # Try hourly alignment first, fall back to daily
                result = self._compute_aligned_correlation(prices1, prices2)

                if result is not None:
                    corr, n_obs, p_value = result
                    sampled_debug(
                        logger,
                        "price_correlation_computed",
                        market1_id=market1_id,
                        market2_id=market2_id,
                        correlation=corr,
                        observations=n_obs,
                        p_value=p_value,
                    )
                    return corr

                sampled_debug(
                    logger,
                    "insufficient_aligned_data_for_correlation",
                    market1_id=market1_id,
                    market2_id=market2_id,
                    prices1_count=len(prices1),
                    prices2_count=len(prices2),
                    min_required=self.config.correlation_min_observations,
                )
                return None

        except Exception as e:
            logger.warning(
                "price_correlation_calculation_failed",
                market1_id=market1_id,
                market2_id=market2_id,
                error=str(e),
            )
            return None

    def _compute_aligned_correlation(
        self,
        prices1: list[tuple[datetime, Decimal]],
        prices2: list[tuple[datetime, Decimal]],
    ) -> Optional[tuple[float, int, float]]:
        """Compute correlation from timestamp-aligned price series.

        Tries hourly alignment first, then daily if insufficient hourly overlap.

        Args:
            prices1: Price series for market 1 as (timestamp, price) tuples.
            prices2: Price series for market 2 as (timestamp, price) tuples.

        Returns:
            Tuple of (correlation, n_observations, p_value) or None.
        """
        min_obs = self.config.correlation_min_observations

        # Try hourly alignment first (more granular)
        result = self._correlate_by_key(
            prices1, prices2, min_obs,
            key_fn=lambda ts: ts.replace(minute=0, second=0, microsecond=0),
        )
        if result is not None:
            return result

        # Fall back to daily alignment (more common timestamps)
        return self._correlate_by_key(
            prices1, prices2, min_obs,
            key_fn=lambda ts: ts.date(),
        )

    def _correlate_by_key(
        self,
        prices1: list[tuple[datetime, Decimal]],
        prices2: list[tuple[datetime, Decimal]],
        min_observations: int,
        key_fn,
    ) -> Optional[tuple[float, int, float]]:
        """Compute Pearson correlation from price series aligned by a key function.

        Args:
            prices1: Price series for market 1.
            prices2: Price series for market 2.
            min_observations: Minimum aligned observations required.
            key_fn: Function to extract alignment key from timestamp
                    (e.g., truncate to hour or extract date).

        Returns:
            Tuple of (correlation, n_observations, p_value) or None.
        """
        # Build price dicts keyed by alignment key (last price per bucket wins)
        dict1: dict = {}
        for ts, price in prices1:
            dict1[key_fn(ts)] = float(price)

        dict2: dict = {}
        for ts, price in prices2:
            dict2[key_fn(ts)] = float(price)

        # Find common keys
        common_keys = sorted(set(dict1.keys()) & set(dict2.keys()))

        if len(common_keys) < min_observations:
            return None

        # Gap regularity check: reject pairs where common timestamps are
        # too sparse/irregular, which creates artificial correlations between
        # illiquid markets that happen to trade at the same rare times.
        # Uses 3x median gap threshold (lenient enough for sparse prediction
        # market data, strict enough to catch genuinely bursty patterns).
        if len(common_keys) >= 3 and hasattr(common_keys[0], '__sub__'):
            gaps = []
            for i in range(1, len(common_keys)):
                gap = common_keys[i] - common_keys[i - 1]
                gap_seconds = gap.total_seconds() if hasattr(gap, 'total_seconds') else float(gap) * 86400
                gaps.append(gap_seconds)
            if gaps:
                median_gap = float(np.median(gaps))
                if median_gap > 0:
                    irregular_count = sum(1 for g in gaps if g > 3.0 * median_gap)
                    irregular_fraction = irregular_count / len(gaps)
                    if irregular_fraction > 0.4:
                        sampled_debug(
                            logger,
                            "irregular_gaps_rejected",
                            common_keys_count=len(common_keys),
                            irregular_fraction=round(irregular_fraction, 3),
                            median_gap_hours=round(median_gap / 3600, 2),
                        )
                        return None

        # Compute aligned log returns for consecutive common keys
        returns1 = []
        returns2 = []
        for i in range(1, len(common_keys)):
            p1_prev = dict1[common_keys[i - 1]]
            p1_curr = dict1[common_keys[i]]
            p2_prev = dict2[common_keys[i - 1]]
            p2_curr = dict2[common_keys[i]]

            if p1_prev > 0 and p1_curr > 0 and p2_prev > 0 and p2_curr > 0:
                returns1.append(math.log(p1_curr / p1_prev))
                returns2.append(math.log(p2_curr / p2_prev))

        if len(returns1) < max(5, min_observations // 2):
            return None

        r1 = np.array(returns1)
        r2 = np.array(returns2)

        # Require non-constant series
        if np.std(r1) == 0 or np.std(r2) == 0:
            return None

        # Pearson correlation with p-value
        corr_coeff, p_value = stats.pearsonr(r1, r2)

        if np.isnan(corr_coeff):
            return None

        # Reject if not significant at alpha=0.01
        # Tightened from 0.10 to reduce false positives in large-scale
        # pairwise testing (404K pairs → ~4K expected false positives at 0.01
        # vs ~40K at 0.10). Weak correlations fall to category defaults.
        if p_value > 0.01:
            sampled_debug(
                logger,
                "price_correlation_not_significant",
                correlation=float(corr_coeff),
                p_value=float(p_value),
                n_observations=len(returns1),
            )
            return None

        return float(corr_coeff), len(returns1), float(p_value)

    def _calculate_log_returns(
        self, prices: list[tuple[datetime, Decimal]]
    ) -> list[float]:
        """Calculate log returns from price series.
        
        Args:
            prices: List of (timestamp, price) tuples.
        
        Returns:
            List of log returns.
        """
        if len(prices) < 2:
            return []
        
        returns = []
        for i in range(1, len(prices)):
            p_prev = float(prices[i - 1][1])
            p_curr = float(prices[i][1])
            
            if p_prev > 0 and p_curr > 0:
                ret = math.log(p_curr / p_prev)
                returns.append(ret)
        
        return returns

    def _estimate_pairwise_correlation(
        self, bet1: ActiveBet, bet2: ActiveBet, markets: dict[str, Market]
    ) -> float:
        """Estimate correlation between two bets (Agent 11 enhanced).
        
        Uses multiple methods in priority order:
        1. Price-based correlation from OHLCV data
        2. Category/keyword defaults
        3. Market overlap detection
        4. Cached historical correlation
        5. Time-based decay
        
        Args:
            bet1: First bet.
            bet2: Second bet.
            markets: Dictionary of markets.
        
        Returns:
            Correlation coefficient [-1.0, 1.0].
        """
        # Check cache first
        cache_key = tuple(sorted([bet1.bet_id, bet2.bet_id]))
        if cache_key in self._correlation_cache:
            cached_corr, cached_time = self._correlation_cache[cache_key]
            age_hours = (datetime.now(timezone.utc) - cached_time).total_seconds() / 3600
            
            if age_hours < (self.config.correlation_cache_ttl_seconds / 3600):
                # Apply time decay to cached value
                decay = self.config.correlation_decay_rate ** age_hours
                return cached_corr * decay
        
        # Check if same market (perfect correlation for opposite outcomes,
        # negative correlation for same outcome in binary market)
        if bet1.market_id == bet2.market_id:
            if bet1.outcome_id == bet2.outcome_id:
                return 1.0  # Same bet
            else:
                # Different outcomes in same binary market: negative correlation
                return -0.8  # Strong negative correlation
        
        # Try price-based correlation first (Agent 11)
        market1 = markets.get(bet1.market_id)
        market2 = markets.get(bet2.market_id)
        
        if market1 and market2:
            price_corr = self.compute_price_correlation(
                bet1.market_id, bet2.market_id, market1, market2
            )
            
            if price_corr is not None:
                # Cache and return price-based correlation
                self._correlation_cache[cache_key] = (price_corr, datetime.now(timezone.utc))
                return price_corr
        
        # Fallback to category/keyword defaults
        if market1 and market2:
            category_corr = self.category_defaults.estimate_correlation(
                market1, market2
            )
            self._correlation_cache[cache_key] = (category_corr, datetime.now(timezone.utc))
            return category_corr

        # Market(s) not found in markets dict — use conservative default
        default_corr = self.category_defaults.DEFAULT_CORRELATION
        self._correlation_cache[cache_key] = (default_corr, datetime.now(timezone.utc))
        return default_corr

    def apply_time_decay(
        self, correlation_matrix: CorrelationMatrix, hours_elapsed: float
    ) -> None:
        """Apply time-based decay to correlation matrix.

        Args:
            correlation_matrix: Correlation matrix to decay.
            hours_elapsed: Hours since last update.
        """
        correlation_matrix.apply_time_decay(hours_elapsed)

    # ============================================================================
    # AUTOMATIC REGIME DETECTION (NEW - prevents stuck-in-crisis bug)
    # ============================================================================

    def detect_regime_from_returns(
        self,
        returns: np.ndarray,
        lookback_window: int = 50,
    ) -> str:
        """Automatically detect market regime from recent returns.

        Regimes are based on realized volatility:
        - calm: Volatility < 2% (annualized)
        - volatile: Volatility 2-5% (annualized)
        - crisis: Volatility > 5% (annualized)

        Args:
            returns: Recent return series (daily or hourly).
            lookback_window: Number of periods to analyze.

        Returns:
            Detected regime: "calm", "volatile", or "crisis".
        """
        if len(returns) < lookback_window:
            logger.warning(
                "insufficient_data_for_regime_detection",
                returns_length=len(returns),
                required=lookback_window,
            )
            return "calm"  # Default to calm if insufficient data

        # Calculate rolling volatility (annualized)
        # Assuming daily returns, multiply by sqrt(252)
        # For hourly returns, multiply by sqrt(252 * 24)
        recent_returns = returns[-lookback_window:]
        volatility = np.std(recent_returns) * np.sqrt(252)  # Annualized

        # Detect regime based on volatility thresholds
        if volatility < 0.02:  # < 2% volatility
            detected_regime = "calm"
        elif volatility < 0.05:  # 2-5% volatility
            detected_regime = "volatile"
        else:  # > 5% volatility
            detected_regime = "crisis"

        logger.info(
            "regime_detected",
            volatility=float(volatility),
            regime=detected_regime,
            previous_regime=self._regime,
            lookback_window=lookback_window,
        )

        return detected_regime

    def update_regime_automatically(
        self,
        returns: np.ndarray,
        force_update: bool = False,
    ) -> None:
        """Update regime automatically based on recent market conditions.

        Should be called periodically (e.g., every hour or day) to ensure
        regime stays synchronized with actual market volatility.

        Args:
            returns: Recent return series.
            force_update: If True, always update regime. If False, only update if
                          regime changes.
        """
        detected_regime = self.detect_regime_from_returns(returns)

        if detected_regime != self._regime or force_update:
            old_regime = self._regime
            self._regime = detected_regime

            logger.warning(
                "regime_auto_updated",
                old_regime=old_regime,
                new_regime=detected_regime,
                force_update=force_update,
            )

            # Alert if transitioning FROM crisis (important for monitoring)
            if old_regime == "crisis" and detected_regime != "crisis":
                logger.info(
                    "crisis_regime_ended",
                    message="Market volatility has normalized. "
                            "Correlation adjustments returning to normal.",
                    old_regime=old_regime,
                    new_regime=detected_regime,
                )

            # Alert if transitioning TO crisis (important for risk management)
            if old_regime != "crisis" and detected_regime == "crisis":
                logger.critical(
                    "crisis_regime_detected",
                    message="Market volatility has spiked. "
                            "Correlations will be increased for conservative sizing.",
                    old_regime=old_regime,
                    new_regime=detected_regime,
                )

    def clear_cache(self) -> None:
        """Clear correlation cache."""
        self._correlation_cache.clear()
