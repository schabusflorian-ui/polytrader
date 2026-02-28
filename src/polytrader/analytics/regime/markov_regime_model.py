"""
Markov Regime Model - Hidden Markov Model for Market Regime Detection.

Uses Hidden Markov Models to:
1. Detect current market regime from observable data
2. Estimate transition probabilities between regimes
3. Forecast future regime probabilities
4. Calculate expected regime duration

Regimes:
- CALM: Low volatility, mean-reverting (good for mean reversion strategies)
- TRENDING: Directional momentum (good for momentum strategies)
- VOLATILE: High volatility, uncertain (good for tail risk strategies)
- CRISIS: Extreme moves, fat tails (reduce exposure, increase hedges)
- EFFICIENT: Tight spreads, fast arbitrage (limited opportunities)
- INEFFICIENT: Wide spreads, slow arbitrage (more opportunities)

Applications:
- Dynamic strategy selection based on regime
- Position sizing based on regime stability
- Risk management based on regime transitions

For the canonical regime detector, see: polytrader.signals.polymarket.regime_detector

Unified regime types are defined in: polytrader.core.types
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Dict, List, Optional

import numpy as np
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from polytrader.core.logging import get_logger
from polytrader.core.types import MarketRegime as UnifiedMarketRegime

logger = get_logger(__name__)


class MarketRegime(str, Enum):
    """Market regime classification for Markov model.
    
    Note: This is a local enum for the Markov model. Use UnifiedMarketRegime
    from polytrader.core.types for cross-module compatibility.
    """
    CALM = "calm"  # Low vol, mean-reverting
    TRENDING = "trending"  # Directional momentum
    VOLATILE = "volatile"  # High vol, uncertain direction
    CRISIS = "crisis"  # Extreme moves, fat tails
    EFFICIENT = "efficient"  # Tight spreads, fast arbitrage
    INEFFICIENT = "inefficient"  # Wide spreads, slow arbitrage
    
    def to_unified(self) -> UnifiedMarketRegime:
        """Convert to unified MarketRegime type.
        
        Returns:
            Equivalent UnifiedMarketRegime value.
        """
        mapping = {
            MarketRegime.CALM: UnifiedMarketRegime.CALM,
            MarketRegime.TRENDING: UnifiedMarketRegime.TRENDING,
            MarketRegime.VOLATILE: UnifiedMarketRegime.VOLATILE,
            MarketRegime.CRISIS: UnifiedMarketRegime.CRISIS,
            MarketRegime.EFFICIENT: UnifiedMarketRegime.EFFICIENT,
            MarketRegime.INEFFICIENT: UnifiedMarketRegime.INEFFICIENT,
        }
        return mapping.get(self, UnifiedMarketRegime.UNKNOWN)


@dataclass
class RegimeState:
    """Current regime state with probabilities."""
    current_regime: MarketRegime
    regime_probabilities: Dict[MarketRegime, float]  # P(regime | data)
    transition_probabilities: Dict[MarketRegime, Dict[MarketRegime, float]]  # P(next | current)
    expected_duration_days: float  # Expected days in current regime
    regime_start_date: datetime
    confidence: float = 0.0  # Confidence in regime classification


@dataclass
class RegimeTransition:
    """Regime transition event."""
    timestamp: datetime
    from_regime: MarketRegime
    to_regime: MarketRegime
    transition_probability: float
    trigger_indicators: Dict[str, float]


class MarkovRegimeModel:
    """
    Hidden Markov Model for market regime detection and forecasting.
    
    Methodology:
    1. Define hidden states (regimes) and observable variables
    2. Estimate transition matrix from historical data
    3. Use Viterbi algorithm to decode most likely state sequence
    4. Use forward algorithm to calculate state probabilities
    5. Forecast future regimes using transition matrix powers
    
    Observable Variables:
    - Returns volatility
    - Price momentum
    - Volume
    - Spread
    - Flow imbalance
    
    Hidden States:
    - Market regimes (CALM, TRENDING, VOLATILE, CRISIS, etc.)
    """
    
    # Default transition matrix (calibrated from typical market behavior)
    DEFAULT_TRANSITION_MATRIX = {
        MarketRegime.CALM: {
            MarketRegime.CALM: 0.85,
            MarketRegime.TRENDING: 0.08,
            MarketRegime.VOLATILE: 0.05,
            MarketRegime.CRISIS: 0.02,
            MarketRegime.EFFICIENT: 0.0,
            MarketRegime.INEFFICIENT: 0.0,
        },
        MarketRegime.TRENDING: {
            MarketRegime.CALM: 0.15,
            MarketRegime.TRENDING: 0.70,
            MarketRegime.VOLATILE: 0.10,
            MarketRegime.CRISIS: 0.05,
            MarketRegime.EFFICIENT: 0.0,
            MarketRegime.INEFFICIENT: 0.0,
        },
        MarketRegime.VOLATILE: {
            MarketRegime.CALM: 0.20,
            MarketRegime.TRENDING: 0.15,
            MarketRegime.VOLATILE: 0.55,
            MarketRegime.CRISIS: 0.10,
            MarketRegime.EFFICIENT: 0.0,
            MarketRegime.INEFFICIENT: 0.0,
        },
        MarketRegime.CRISIS: {
            MarketRegime.CALM: 0.10,
            MarketRegime.TRENDING: 0.10,
            MarketRegime.VOLATILE: 0.40,
            MarketRegime.CRISIS: 0.40,
            MarketRegime.EFFICIENT: 0.0,
            MarketRegime.INEFFICIENT: 0.0,
        },
        MarketRegime.EFFICIENT: {
            MarketRegime.CALM: 0.0,
            MarketRegime.TRENDING: 0.0,
            MarketRegime.VOLATILE: 0.0,
            MarketRegime.CRISIS: 0.0,
            MarketRegime.EFFICIENT: 0.80,
            MarketRegime.INEFFICIENT: 0.20,
        },
        MarketRegime.INEFFICIENT: {
            MarketRegime.CALM: 0.0,
            MarketRegime.TRENDING: 0.0,
            MarketRegime.VOLATILE: 0.0,
            MarketRegime.CRISIS: 0.0,
            MarketRegime.EFFICIENT: 0.25,
            MarketRegime.INEFFICIENT: 0.75,
        },
    }
    
    # Regime-specific emission parameters (volatility thresholds)
    REGIME_VOLATILITY_PARAMS = {
        MarketRegime.CALM: (0.0, 0.15),  # Low volatility
        MarketRegime.TRENDING: (0.10, 0.30),  # Moderate volatility
        MarketRegime.VOLATILE: (0.25, 0.50),  # High volatility
        MarketRegime.CRISIS: (0.40, 1.0),  # Extreme volatility
    }
    
    def __init__(
        self,
        session: Optional[AsyncSession] = None,
        n_regimes: int = 4,  # CALM, TRENDING, VOLATILE, CRISIS
        lookback_days: int = 365,
    ):
        """
        Initialize the MarkovRegimeModel.
        
        Args:
            session: Database session (optional)
            n_regimes: Number of regimes to model
            lookback_days: Days of history for calibration
        """
        self.session = session
        self.n_regimes = n_regimes
        self.lookback_days = lookback_days
        
        # Initialize transition matrix
        self.transition_matrix = self._build_transition_matrix()
        
        # Stationary distribution (equilibrium probabilities)
        self.stationary_distribution = self._calculate_stationary_distribution()
        
        # Current state
        self.current_regime: Optional[MarketRegime] = None
        self.regime_history: List[tuple[datetime, MarketRegime]] = []
        
        self.logger = logger
    
    def _build_transition_matrix(self) -> np.ndarray:
        """Build transition matrix from default values."""
        regimes = [MarketRegime.CALM, MarketRegime.TRENDING, 
                   MarketRegime.VOLATILE, MarketRegime.CRISIS]
        
        n = len(regimes)
        matrix = np.zeros((n, n))
        
        for i, from_regime in enumerate(regimes):
            for j, to_regime in enumerate(regimes):
                matrix[i, j] = self.DEFAULT_TRANSITION_MATRIX[from_regime].get(to_regime, 0)
        
        return matrix
    
    def _calculate_stationary_distribution(self) -> np.ndarray:
        """Calculate stationary distribution (eigenvector method)."""
        # Stationary distribution π satisfies: π = π @ T
        # Equivalent to finding eigenvector of T' with eigenvalue 1
        
        eigenvalues, eigenvectors = np.linalg.eig(self.transition_matrix.T)
        
        # Find eigenvector for eigenvalue closest to 1
        idx = np.argmin(np.abs(eigenvalues - 1))
        stationary = np.real(eigenvectors[:, idx])
        
        # Normalize to sum to 1
        stationary = stationary / stationary.sum()
        
        return stationary
    
    async def fit(
        self,
        market_id: Optional[str] = None,
        category: Optional[str] = None
    ) -> None:
        """
        Fit HMM using historical market data.
        
        Uses Baum-Welch algorithm to estimate:
        - Transition probabilities
        - Emission parameters
        
        Args:
            market_id: Specific market (optional)
            category: Market category (optional)
        """
        if not self.session:
            self.logger.warning("no_session_using_default_parameters")
            return
        
        # Get historical data
        observations = await self._get_historical_observations(market_id, category)
        
        if len(observations) < 50:
            self.logger.warning("insufficient_data_for_fitting", count=len(observations))
            return
        
        # Simplified fitting: estimate regime from volatility
        # Full Baum-Welch would be more sophisticated
        regime_counts = self._estimate_regimes_from_volatility(observations)
        
        # Update transition matrix based on observed transitions
        self._update_transition_matrix(regime_counts)
        
        self.logger.info(
            "hmm_fitted",
            observations=len(observations),
            regime_counts=regime_counts
        )
    
    async def _get_historical_observations(
        self,
        market_id: Optional[str],
        category: Optional[str]
    ) -> List[Dict]:
        """Get historical observations for HMM fitting."""
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        
        # Build query
        params = {"cutoff_date": cutoff_date}
        filters = []
        
        if market_id:
            filters.append("market_id = :market_id")
            params["market_id"] = market_id
        if category:
            filters.append("category = :category")
            params["category"] = category
        
        where_clause = " AND ".join(filters) if filters else "1=1"
        
        query = text(f"""
            SELECT 
                date_trunc('day', timestamp) as date,
                AVG(close) as avg_price,
                STDDEV(close) as volatility,
                SUM(volume) as total_volume
            FROM ohlcv_bars
            WHERE timestamp >= :cutoff_date
              AND {where_clause}
            GROUP BY date_trunc('day', timestamp)
            ORDER BY date
        """)
        
        result = await self.session.execute(query, params)
        
        observations = []
        for row in result.fetchall():
            observations.append({
                "date": row.date,
                "volatility": float(row.volatility) if row.volatility else 0,
                "volume": float(row.total_volume) if row.total_volume else 0,
            })
        
        return observations
    
    def _estimate_regimes_from_volatility(
        self,
        observations: List[Dict]
    ) -> Dict[MarketRegime, int]:
        """Estimate regime from volatility (simplified)."""
        counts = {regime: 0 for regime in MarketRegime}
        
        for obs in observations:
            vol = obs.get("volatility", 0)
            
            # Classify based on volatility thresholds
            if vol < 0.15:
                regime = MarketRegime.CALM
            elif vol < 0.25:
                regime = MarketRegime.TRENDING
            elif vol < 0.40:
                regime = MarketRegime.VOLATILE
            else:
                regime = MarketRegime.CRISIS
            
            counts[regime] += 1
        
        return counts
    
    def _update_transition_matrix(
        self,
        regime_counts: Dict[MarketRegime, int]
    ) -> None:
        """Update transition matrix based on observed counts."""
        # This is a simplified update - full EM would be more rigorous
        total = sum(regime_counts.values())
        if total == 0:
            return
        
        # Adjust transition matrix slightly based on observed frequencies
        regimes = [MarketRegime.CALM, MarketRegime.TRENDING,
                   MarketRegime.VOLATILE, MarketRegime.CRISIS]
        
        for i, regime in enumerate(regimes):
            observed_freq = regime_counts.get(regime, 0) / total
            
            # Increase self-transition probability if regime is common
            self.transition_matrix[i, i] = (
                0.7 * self.transition_matrix[i, i] +
                0.3 * min(observed_freq * 2, 0.9)
            )
        
        # Normalize rows
        row_sums = self.transition_matrix.sum(axis=1, keepdims=True)
        self.transition_matrix = self.transition_matrix / row_sums
    
    def predict_regime(
        self,
        volatility: float,
        momentum: float = 0.0,
        spread: float = 0.0
    ) -> RegimeState:
        """
        Predict current regime from observable data.
        
        Uses a combination of rule-based classification and
        HMM state probabilities.
        
        Args:
            volatility: Current volatility measure
            momentum: Price momentum
            spread: Bid-ask spread
            
        Returns:
            RegimeState with probabilities
        """
        # Rule-based regime detection
        if volatility > 0.40:
            primary_regime = MarketRegime.CRISIS
        elif volatility > 0.25:
            primary_regime = MarketRegime.VOLATILE
        elif abs(momentum) > 0.02:
            primary_regime = MarketRegime.TRENDING
        else:
            primary_regime = MarketRegime.CALM
        
        # Calculate regime probabilities based on emissions
        regime_probs = self._calculate_emission_probabilities(
            volatility, momentum, spread
        )
        
        # Get transition probabilities for current regime
        regime_idx = [MarketRegime.CALM, MarketRegime.TRENDING,
                      MarketRegime.VOLATILE, MarketRegime.CRISIS].index(primary_regime)
        
        transition_probs = {}
        regimes = [MarketRegime.CALM, MarketRegime.TRENDING,
                   MarketRegime.VOLATILE, MarketRegime.CRISIS]
        
        for i, regime in enumerate(regimes):
            transition_probs[regime] = {}
            for j, next_regime in enumerate(regimes):
                transition_probs[regime][next_regime] = float(
                    self.transition_matrix[i, j]
                )
        
        # Calculate expected duration
        self_transition_prob = self.transition_matrix[regime_idx, regime_idx]
        expected_duration = 1 / (1 - self_transition_prob) if self_transition_prob < 1 else float('inf')
        
        # Calculate confidence
        confidence = regime_probs.get(primary_regime, 0.5)
        
        return RegimeState(
            current_regime=primary_regime,
            regime_probabilities=regime_probs,
            transition_probabilities=transition_probs,
            expected_duration_days=expected_duration,
            regime_start_date=datetime.now(timezone.utc),
            confidence=confidence
        )
    
    def _calculate_emission_probabilities(
        self,
        volatility: float,
        momentum: float,
        spread: float
    ) -> Dict[MarketRegime, float]:
        """Calculate emission probabilities P(observations | regime)."""
        probs = {}
        
        # Gaussian-like emission based on volatility
        for regime, (vol_low, vol_high) in self.REGIME_VOLATILITY_PARAMS.items():
            vol_mid = (vol_low + vol_high) / 2
            vol_std = (vol_high - vol_low) / 4
            
            if vol_std > 0:
                # Gaussian probability
                z = (volatility - vol_mid) / vol_std
                prob = np.exp(-0.5 * z ** 2)
            else:
                prob = 1.0 if vol_low <= volatility <= vol_high else 0.1
            
            probs[regime] = prob
        
        # Add efficiency regimes based on spread
        probs[MarketRegime.EFFICIENT] = max(0, 1 - spread * 10)  # Low spread = efficient
        probs[MarketRegime.INEFFICIENT] = min(1, spread * 10)  # High spread = inefficient
        
        # Normalize
        total = sum(probs.values())
        if total > 0:
            probs = {k: v / total for k, v in probs.items()}
        
        return probs
    
    def forecast_regime_probability(
        self,
        current_regime: MarketRegime,
        horizon_days: int
    ) -> Dict[MarketRegime, float]:
        """
        Forecast regime probabilities N days ahead.
        
        Uses: P(regime_t+n | regime_t) = T^n @ current_state
        
        Args:
            current_regime: Current regime
            horizon_days: Days ahead to forecast
            
        Returns:
            Dictionary of regime probabilities
        """
        regimes = [MarketRegime.CALM, MarketRegime.TRENDING,
                   MarketRegime.VOLATILE, MarketRegime.CRISIS]
        
        # Get current regime index
        try:
            regime_idx = regimes.index(current_regime)
        except ValueError:
            regime_idx = 0  # Default to CALM
        
        # Create one-hot current state
        current_state = np.zeros(len(regimes))
        current_state[regime_idx] = 1.0
        
        # Apply transition matrix N times
        future_state = current_state @ np.linalg.matrix_power(
            self.transition_matrix, horizon_days
        )
        
        # Convert to dictionary
        return {regime: float(prob) for regime, prob in zip(regimes, future_state)}
    
    def calculate_expected_duration(
        self,
        regime: MarketRegime
    ) -> float:
        """
        Calculate expected duration of a regime in days.
        
        E[duration] = 1 / (1 - P(stay in regime))
        
        Args:
            regime: Regime to calculate duration for
            
        Returns:
            Expected days in regime
        """
        regimes = [MarketRegime.CALM, MarketRegime.TRENDING,
                   MarketRegime.VOLATILE, MarketRegime.CRISIS]
        
        try:
            regime_idx = regimes.index(regime)
        except ValueError:
            return 1.0
        
        stay_prob = self.transition_matrix[regime_idx, regime_idx]
        
        if stay_prob >= 1:
            return float('inf')
        
        return 1 / (1 - stay_prob)
    
    def detect_regime_change(
        self,
        previous_regime: MarketRegime,
        new_observations: Dict[str, float]
    ) -> Optional[RegimeTransition]:
        """
        Detect if regime has changed based on new observations.
        
        Args:
            previous_regime: Previous regime
            new_observations: New observable data
            
        Returns:
            RegimeTransition if change detected, None otherwise
        """
        # Predict current regime
        volatility = new_observations.get("volatility", 0.2)
        momentum = new_observations.get("momentum", 0.0)
        spread = new_observations.get("spread", 0.01)
        
        new_state = self.predict_regime(volatility, momentum, spread)
        
        if new_state.current_regime != previous_regime:
            # Calculate transition probability
            regimes = [MarketRegime.CALM, MarketRegime.TRENDING,
                       MarketRegime.VOLATILE, MarketRegime.CRISIS]
            
            try:
                from_idx = regimes.index(previous_regime)
                to_idx = regimes.index(new_state.current_regime)
                trans_prob = float(self.transition_matrix[from_idx, to_idx])
            except ValueError:
                trans_prob = 0.1
            
            self.logger.info(
                "regime_change_detected",
                from_regime=previous_regime.value,
                to_regime=new_state.current_regime.value,
                probability=trans_prob
            )
            
            return RegimeTransition(
                timestamp=datetime.now(timezone.utc),
                from_regime=previous_regime,
                to_regime=new_state.current_regime,
                transition_probability=trans_prob,
                trigger_indicators=new_observations
            )
        
        return None
    
    def get_optimal_strategy_weights(
        self,
        current_regime: MarketRegime
    ) -> Dict[str, float]:
        """
        Get optimal strategy weights for a given regime.
        
        Different strategies work better in different regimes:
        - CALM: Mean reversion, market making
        - TRENDING: Momentum, trend following
        - VOLATILE: Tail risk, volatility trading
        - CRISIS: Hedging, cash
        
        Args:
            current_regime: Current market regime
            
        Returns:
            Dictionary of strategy -> weight
        """
        strategy_weights = {
            MarketRegime.CALM: {
                "mean_reversion": 0.35,
                "market_making": 0.30,
                "arbitrage": 0.25,
                "momentum": 0.10,
            },
            MarketRegime.TRENDING: {
                "momentum": 0.40,
                "trend_following": 0.30,
                "information_flow": 0.20,
                "mean_reversion": 0.10,
            },
            MarketRegime.VOLATILE: {
                "tail_risk": 0.35,
                "volatility_trading": 0.30,
                "arbitrage": 0.25,
                "mean_reversion": 0.10,
            },
            MarketRegime.CRISIS: {
                "tail_risk": 0.50,
                "hedging": 0.30,
                "cash": 0.20,
            },
            MarketRegime.EFFICIENT: {
                "market_making": 0.40,
                "arbitrage": 0.40,
                "value": 0.20,
            },
            MarketRegime.INEFFICIENT: {
                "value": 0.40,
                "information": 0.30,
                "mean_reversion": 0.30,
            },
        }
        
        return strategy_weights.get(current_regime, {"balanced": 1.0})
