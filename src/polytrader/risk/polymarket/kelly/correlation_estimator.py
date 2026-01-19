"""
Correlation and variance estimation for Kelly bet sizing.

Estimates correlation matrix between active bets and variance of returns
for portfolio optimization.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional
import math

import numpy as np

from polytrader.core.logging import get_logger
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
        """Category and keyword-based correlation defaults."""

    def estimate_correlation_matrix(
        self, active_bets: list[ActiveBet], markets: dict[str, Market]
    ) -> CorrelationMatrix:
        """Estimate correlation matrix for active bets.
        
        Args:
            active_bets: List of active bets.
            markets: Dictionary of market_id -> Market.
        
        Returns:
            Correlation matrix for all active bets.
        """
        if not active_bets:
            # Empty matrix - use 0x0 shape
            return CorrelationMatrix(
                bet_ids=[],
                matrix=np.array([]).reshape(0, 0),
                last_updated=datetime.utcnow(),
                decay_factor=self.config.correlation_decay_rate,
            )
        
        bet_ids = [bet.bet_id for bet in active_bets]
        n = len(bet_ids)
        
        # NEW: Try to get pre-calculated correlations from expert metrics database
        if self.database:
            try:
                from polytrader.data.storage.repositories.expert_repositories import (
                    PortfolioCorrelationRepository
                )
                
                with self.database.session() as session:
                    corr_repo = PortfolioCorrelationRepository(session)
                    
                    # Get recent correlations (last 24 hours)
                    recent_correlations = corr_repo.get_recent_correlations(hours=24)
                    
                    if recent_correlations and len(recent_correlations) > 0:
                        # Build matrix from database correlations
                        logger.info("using_db_correlations", count=len(recent_correlations))
                        
                        # Initialize with identity
                        corr_matrix = np.eye(n)
                        
                        # Fill from database
                        corr_map = {}
                        for corr in recent_correlations:
                            key = (corr.position_id_1, corr.position_id_2)
                            corr_map[key] = float(corr.correlation)
                        
                        # Apply to matrix
                        for i, bet1_id in enumerate(bet_ids):
                            for j, bet2_id in enumerate(bet_ids):
                                if i != j:
                                    key = (min(bet1_id, bet2_id), max(bet1_id, bet2_id))
                                    if key in corr_map:
                                        corr_matrix[i, j] = corr_map[key]
                        
                        logger.info("correlation_matrix_from_db", shape=corr_matrix.shape)
                        
                        return CorrelationMatrix(
                            bet_ids=bet_ids,
                            matrix=corr_matrix,
                            last_updated=datetime.utcnow(),
                            decay_factor=self.config.correlation_decay_rate,
                        )
            except Exception as e:
                logger.warning("db_correlation_fallback", error=str(e))
        
        # FALLBACK: Calculate correlations using existing logic
        # Initialize correlation matrix
        corr_matrix = np.eye(n)  # Start with identity (uncorrelated)
        
        # Fill in correlations
        for i, bet1 in enumerate(active_bets):
            for j, bet2 in enumerate(active_bets):
                if i == j:
                    continue  # Diagonal is already 1.0
                
                if i < j:  # Only compute upper triangle
                    correlation = self._estimate_pairwise_correlation(
                        bet1, bet2, markets
                    )
                    corr_matrix[i, j] = correlation
                    corr_matrix[j, i] = correlation  # Symmetric
        
        # Apply regime-dependent adjustments
        corr_matrix = self._apply_regime_adjustments(corr_matrix)
        
        # NEW: Store calculated correlations in expert metrics database
        if self.database:
            try:
                from polytrader.data.storage.repositories.expert_repositories import (
                    PortfolioCorrelationRepository
                )
                
                with self.database.session() as session:
                    corr_repo = PortfolioCorrelationRepository(session)
                    
                    # Store each pairwise correlation
                    stored_count = 0
                    for i, bet1_id in enumerate(bet_ids):
                        for j, bet2_id in enumerate(bet_ids):
                            if i < j:  # Only store upper triangle
                                try:
                                    corr_repo.create_correlation({
                                        'position_id_1': bet1_id,
                                        'position_id_2': bet2_id,
                                        'correlation': float(corr_matrix[i, j]),
                                        'calculation_timestamp': datetime.utcnow(),
                                        'lookback_hours': getattr(self.config, 'correlation_lookback_hours', 168),
                                        'n_observations': 100,  # Default estimate
                                    })
                                    stored_count += 1
                                except Exception as e:
                                    logger.warning("correlation_storage_failed", 
                                                 bet1=bet1_id[:16], 
                                                 bet2=bet2_id[:16], 
                                                 error=str(e))
                    
                    session.commit()
                    logger.info("correlations_stored_to_db", pairs=stored_count)
            except Exception as e:
                logger.warning("db_correlation_storage_failed", error=str(e))
        
        return CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=corr_matrix,
            last_updated=datetime.utcnow(),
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
                last_updated=datetime.utcnow(),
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
            last_updated=datetime.utcnow(),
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
    
    def _apply_regime_adjustments(self, corr_matrix: np.ndarray) -> np.ndarray:
        """Apply regime-dependent adjustments to correlation matrix.
        
        In volatile/crisis regimes, correlations increase as markets
        move together more.
        
        Args:
            corr_matrix: Base correlation matrix.
        
        Returns:
            Adjusted correlation matrix.
        """
        if self._regime == "calm":
            # No adjustment
            return corr_matrix
        elif self._regime == "volatile":
            # Increase correlations by 20%
            # Off-diagonal elements move towards 1.0
            mask = ~np.eye(len(corr_matrix), dtype=bool)
            corr_matrix[mask] = corr_matrix[mask] * 0.8 + 0.2 * np.sign(corr_matrix[mask])
            corr_matrix = np.clip(corr_matrix, -1.0, 1.0)
        elif self._regime == "crisis":
            # Strong increase in correlations (everything correlated)
            mask = ~np.eye(len(corr_matrix), dtype=bool)
            corr_matrix[mask] = corr_matrix[mask] * 0.5 + 0.5 * np.sign(corr_matrix[mask])
            corr_matrix = np.clip(corr_matrix, -1.0, 1.0)
        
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
        
        Fetches OHLCV data, calculates returns, and computes Pearson correlation.
        Returns None if insufficient data.
        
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
                    timeframe="1h",
                )
                
                prices1 = prices_by_market.get(market1_id, [])
                prices2 = prices_by_market.get(market2_id, [])
                
                # Check minimum observations
                if (
                    len(prices1) < self.config.correlation_min_observations
                    or len(prices2) < self.config.correlation_min_observations
                ):
                    logger.debug(
                        "insufficient_price_data_for_correlation",
                        market1_id=market1_id,
                        market2_id=market2_id,
                        prices1_count=len(prices1),
                        prices2_count=len(prices2),
                        min_required=self.config.correlation_min_observations,
                    )
                    return None
                
                # Calculate log returns
                returns1 = self._calculate_log_returns(prices1)
                returns2 = self._calculate_log_returns(prices2)
                
                if len(returns1) < 2 or len(returns2) < 2:
                    return None
                
                # Align time series (use minimum length)
                min_len = min(len(returns1), len(returns2))
                returns1_aligned = returns1[-min_len:]
                returns2_aligned = returns2[-min_len:]
                
                # Calculate Pearson correlation
                if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
                    corr = float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
                    
                    # Handle NaN
                    if np.isnan(corr):
                        return None
                    
                    logger.debug(
                        "price_correlation_computed",
                        market1_id=market1_id,
                        market2_id=market2_id,
                        correlation=corr,
                        observations=min_len,
                    )
                    
                    return corr
                
                return None
                
        except Exception as e:
            logger.warning(
                "price_correlation_calculation_failed",
                market1_id=market1_id,
                market2_id=market2_id,
                error=str(e),
            )
            return None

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
            age_hours = (datetime.utcnow() - cached_time).total_seconds() / 3600
            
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
                self._correlation_cache[cache_key] = (price_corr, datetime.utcnow())
                return price_corr
        
        # Fallback to category/keyword defaults (Agent 11)
        if market1 and market2:
            category_corr = self.category_defaults.estimate_correlation(
                market1, market2
            )
            
            # Cache and return
            self._correlation_cache[cache_key] = (category_corr, datetime.utcnow())
            return category_corr
        
        # Legacy fallbacks
        # Category-based correlation
        category_corr = self._category_correlation(bet1, bet2, markets)
        
        # Market overlap detection (same underlying event)
        overlap_corr = self._market_overlap_correlation(bet1, bet2, markets)
        
        # Combine heuristics (take maximum as conservative estimate)
        correlation = max(category_corr, overlap_corr)
        
        # Cache the result
        self._correlation_cache[cache_key] = (correlation, datetime.utcnow())
        
        return correlation

    def _category_correlation(
        self, bet1: ActiveBet, bet2: ActiveBet, markets: dict[str, Market]
    ) -> float:
        """Estimate correlation based on market categories.
        
        Bets in the same category are more likely to be correlated
        (e.g., politics, sports, economics).
        
        Args:
            bet1: First bet.
            bet2: Second bet.
            markets: Dictionary of markets.
        
        Returns:
            Category-based correlation [0.0, 1.0].
        """
        # Get categories
        cat1 = bet1.category or self._get_category(bet1.market_id, markets)
        cat2 = bet2.category or self._get_category(bet2.market_id, markets)
        
        if cat1 and cat2:
            if cat1 == cat2:
                return 0.3  # Moderate correlation within category
            else:
                return 0.0  # Uncorrelated across categories
        
        return 0.0  # Default to uncorrelated

    def _market_overlap_correlation(
        self, bet1: ActiveBet, bet2: ActiveBet, markets: dict[str, Market]
    ) -> float:
        """Detect market overlap (same underlying event).
        
        If markets are about the same event (e.g., "Will X win?" and
        "Will X get >50% votes?"), they are highly correlated.
        
        Args:
            bet1: First bet.
            bet2: Second bet.
            markets: Dictionary of markets.
        
        Returns:
            Overlap-based correlation [0.0, 1.0].
        """
        market1 = markets.get(bet1.market_id)
        market2 = markets.get(bet2.market_id)
        
        if not market1 or not market2:
            return 0.0
        
        # Simple heuristic: check if questions are similar
        # (In production, could use NLP similarity)
        question1 = market1.question.lower()
        question2 = market2.question.lower()
        
        # Check for common keywords (simple heuristic)
        words1 = set(question1.split())
        words2 = set(question2.split())
        
        if len(words1) > 0 and len(words2) > 0:
            overlap = len(words1 & words2) / max(len(words1), len(words2))
            if overlap > 0.5:  # >50% word overlap
                return 0.6  # High correlation
            elif overlap > 0.3:  # >30% word overlap
                return 0.3  # Moderate correlation
        
        return 0.0

    def _get_category(self, market_id: str, markets: dict[str, Market]) -> Optional[str]:
        """Get category for a market.
        
        Args:
            market_id: Market ID.
            markets: Dictionary of markets.
        
        Returns:
            Category or None.
        """
        market = markets.get(market_id)
        return market.category if market else None

    def apply_time_decay(
        self, correlation_matrix: CorrelationMatrix, hours_elapsed: float
    ) -> None:
        """Apply time-based decay to correlation matrix.
        
        Args:
            correlation_matrix: Correlation matrix to decay.
            hours_elapsed: Hours since last update.
        """
        correlation_matrix.apply_time_decay(hours_elapsed)
        
        # Also decay cache
        now = datetime.utcnow()
        decayed_cache = {}
        for key, (corr, timestamp) in self._correlation_cache.items():
            age_hours = (now - timestamp).total_seconds() / 3600
            if age_hours < (self.config.correlation_cache_ttl_seconds / 3600):
                decay = self.config.correlation_decay_rate ** age_hours
                decayed_cache[key] = (corr * decay, timestamp)
        self._correlation_cache = decayed_cache

    def clear_cache(self) -> None:
        """Clear correlation cache."""
        self._correlation_cache.clear()
