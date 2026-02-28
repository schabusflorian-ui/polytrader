"""
Unified Regime Service - Single source of truth for market regime.

Project 1.3 from Self-Learning Implementation Plan.

This consolidates the multiple regime detectors into a single service:
- signals/polymarket/regime_detector.py (canonical detector)
- analytics/factors/regime_detector.py (factor-specific)
- signals/polymarket/stable_regime_provider.py (stability layer)

Other components should import from this module rather than using
detectors directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, TYPE_CHECKING

import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.types import (
    MarketRegime,
    RiskRegime,
    KellyRegime,
)

if TYPE_CHECKING:
    from polytrader.data.storage.database import Database

logger = get_logger(__name__)


@dataclass
class RegimeState:
    """Current regime state with metadata."""

    market_regime: MarketRegime
    """Current market regime (trending, mean-reverting, etc.)."""

    risk_regime: RiskRegime
    """Current risk regime (normal, elevated, volatile, stress, crisis)."""

    kelly_regime: KellyRegime
    """Kelly sizing regime (calm, volatile, crisis)."""

    confidence: float
    """Confidence in regime classification (0.0 to 1.0)."""

    volatility: float
    """Current volatility measure."""

    trend_strength: float
    """Trend strength (0.0 to 1.0)."""

    last_updated: datetime
    """When this state was last updated."""

    stable_since: Optional[datetime] = None
    """When this regime became stable (if using stability filter)."""


@dataclass
class RegimeAdjustments:
    """Parameter adjustments for current regime."""

    position_scale: float
    """Position sizing multiplier (0.0 to 1.0+)."""

    kelly_fraction: float
    """Kelly fraction to use."""

    momentum_weight: float
    """Momentum factor weight."""

    liquidity_weight: float
    """Liquidity factor weight."""

    volatility_weight: float
    """Volatility factor weight."""


# Default adjustments per regime
REGIME_ADJUSTMENTS: Dict[MarketRegime, RegimeAdjustments] = {
    MarketRegime.TRENDING: RegimeAdjustments(
        position_scale=1.0,
        kelly_fraction=0.25,
        momentum_weight=0.70,
        liquidity_weight=0.15,
        volatility_weight=0.15,
    ),
    MarketRegime.MEAN_REVERTING: RegimeAdjustments(
        position_scale=1.0,
        kelly_fraction=0.25,
        momentum_weight=0.40,
        liquidity_weight=0.40,
        volatility_weight=0.20,
    ),
    MarketRegime.VOLATILE: RegimeAdjustments(
        position_scale=0.7,
        kelly_fraction=0.15,
        momentum_weight=0.50,
        liquidity_weight=0.30,
        volatility_weight=0.20,
    ),
    MarketRegime.HIGH_VOLATILITY: RegimeAdjustments(
        position_scale=0.5,
        kelly_fraction=0.10,
        momentum_weight=0.40,
        liquidity_weight=0.35,
        volatility_weight=0.25,
    ),
    MarketRegime.LOW_VOLATILITY: RegimeAdjustments(
        position_scale=1.2,
        kelly_fraction=0.30,
        momentum_weight=0.65,
        liquidity_weight=0.20,
        volatility_weight=0.15,
    ),
    MarketRegime.STABLE: RegimeAdjustments(
        position_scale=1.1,
        kelly_fraction=0.25,
        momentum_weight=0.60,
        liquidity_weight=0.25,
        volatility_weight=0.15,
    ),
    MarketRegime.TRENDING_VOLATILE: RegimeAdjustments(
        position_scale=0.6,
        kelly_fraction=0.15,
        momentum_weight=0.55,
        liquidity_weight=0.25,
        volatility_weight=0.20,
    ),
    MarketRegime.CRISIS: RegimeAdjustments(
        position_scale=0.3,
        kelly_fraction=0.05,
        momentum_weight=0.30,
        liquidity_weight=0.40,
        volatility_weight=0.30,
    ),
    MarketRegime.STRESS: RegimeAdjustments(
        position_scale=0.5,
        kelly_fraction=0.10,
        momentum_weight=0.40,
        liquidity_weight=0.35,
        volatility_weight=0.25,
    ),
    MarketRegime.NORMAL: RegimeAdjustments(
        position_scale=1.0,
        kelly_fraction=0.25,
        momentum_weight=0.55,
        liquidity_weight=0.25,
        volatility_weight=0.20,
    ),
}

# Default for unknown regimes
DEFAULT_ADJUSTMENTS = REGIME_ADJUSTMENTS[MarketRegime.NORMAL]


class RegimeService:
    """
    Single source of truth for market regime.

    Consolidates multiple regime detectors and provides:
    - Current regime state
    - Regime-adjusted parameters
    - Stability filtering
    - Per-market regime tracking

    Usage:
        ```python
        service = RegimeService(database)

        # Update regime from price data
        service.update_from_prices(prices_df)

        # Get current state
        state = service.get_current_state()

        # Get adjustments for current regime
        adjustments = service.get_regime_adjustments()
        position_size *= adjustments.position_scale
        ```
    """

    def __init__(
        self,
        database: Optional["Database"] = None,
        stability_minutes: float = 15.0,
        stability_count: int = 3,
        lookback_hours: int = 24,
    ):
        """
        Initialize regime service.

        Args:
            database: Optional database for persistence.
            stability_minutes: Minutes to confirm regime change.
            stability_count: Consecutive observations to confirm change.
            lookback_hours: Hours of data to analyze for detection.
        """
        self.database = database
        self.stability_minutes = stability_minutes
        self.stability_count = stability_count
        self.lookback_hours = lookback_hours

        # Current global state
        self._current_state: Optional[RegimeState] = None

        # Per-market state
        self._market_states: Dict[str, RegimeState] = {}

        # Stability tracking for global regime
        self._candidate_regime: Optional[MarketRegime] = None
        self._candidate_start: Optional[datetime] = None
        self._candidate_count: int = 0

        # Import detectors lazily to avoid circular imports
        self._canonical_detector = None
        self._factor_detector = None

        logger.info(
            "regime_service_initialized",
            stability_minutes=stability_minutes,
            stability_count=stability_count,
            lookback_hours=lookback_hours,
        )

    def _get_canonical_detector(self):
        """Get or create canonical regime detector."""
        if self._canonical_detector is None:
            from polytrader.signals.polymarket.regime_detector import RegimeDetector

            self._canonical_detector = RegimeDetector(
                lookback_hours=self.lookback_hours,
                database=self.database,
            )
        return self._canonical_detector

    def update_from_prices(
        self,
        price_data: pd.DataFrame,
        volume_data: Optional[pd.DataFrame] = None,
        market_id: Optional[str] = None,
    ) -> RegimeState:
        """
        Update regime from price data.

        Args:
            price_data: DataFrame with 'close' column (and optionally 'high', 'low').
            volume_data: Optional DataFrame with 'volume' column.
            market_id: If provided, update per-market state.

        Returns:
            Updated RegimeState.
        """
        detector = self._get_canonical_detector()
        detection = detector.detect_regime(price_data, volume_data)

        # Convert to unified types
        from polytrader.signals.polymarket.regime_detector import (
            market_regime_to_unified,
        )

        market_regime = market_regime_to_unified(detection.regime)

        # Map to risk and kelly regimes
        risk_regime = self._map_to_risk_regime(
            market_regime, detection.metrics.volatility
        )
        kelly_regime = self._map_to_kelly_regime(market_regime)

        # Create raw state (before stability filter)
        raw_state = RegimeState(
            market_regime=market_regime,
            risk_regime=risk_regime,
            kelly_regime=kelly_regime,
            confidence=detection.confidence,
            volatility=detection.metrics.volatility,
            trend_strength=detection.metrics.trend_strength,
            last_updated=datetime.now(timezone.utc),
        )

        # Apply stability filter for global regime
        if market_id is None:
            stable_state = self._apply_stability_filter(raw_state)
            self._current_state = stable_state
            logger.info(
                "global_regime_updated",
                market_regime=stable_state.market_regime.value,
                risk_regime=stable_state.risk_regime.value,
                kelly_regime=stable_state.kelly_regime.value,
                confidence=stable_state.confidence,
                volatility=stable_state.volatility,
            )
            return stable_state
        else:
            # Per-market state (no stability filter for now)
            self._market_states[market_id] = raw_state
            return raw_state

    def update_from_returns(
        self,
        market_returns: Dict[str, list[float]],
        current_volatility: Optional[float] = None,
    ) -> RegimeState:
        """
        Update regime from market returns (Kelly-compatible interface).

        Args:
            market_returns: Dictionary of market_id -> returns.
            current_volatility: Optional current volatility measure.

        Returns:
            Updated RegimeState.
        """
        detector = self._get_canonical_detector()
        risk_metrics = detector.detect_regime_from_returns(
            market_returns, current_volatility
        )

        # Convert risk regime to market regime
        from polytrader.signals.polymarket.regime_detector import (
            RiskMarketRegime,
        )

        market_regime = self._risk_to_market_regime(risk_metrics.regime)
        kelly_regime = self._map_to_kelly_regime(market_regime)

        raw_state = RegimeState(
            market_regime=market_regime,
            risk_regime=risk_metrics.regime.to_unified(),
            kelly_regime=kelly_regime,
            confidence=risk_metrics.confidence,
            volatility=risk_metrics.volatility,
            trend_strength=0.0,  # Not available from returns
            last_updated=datetime.now(timezone.utc),
        )

        stable_state = self._apply_stability_filter(raw_state)
        self._current_state = stable_state
        return stable_state

    def get_current_state(self) -> Optional[RegimeState]:
        """Get current global regime state."""
        return self._current_state

    def get_market_state(self, market_id: str) -> Optional[RegimeState]:
        """Get regime state for a specific market."""
        return self._market_states.get(market_id)

    def get_current_regime(self) -> MarketRegime:
        """Get current market regime (convenience method)."""
        if self._current_state:
            return self._current_state.market_regime
        return MarketRegime.NORMAL

    def get_risk_regime(self) -> RiskRegime:
        """Get current risk regime (convenience method)."""
        if self._current_state:
            return self._current_state.risk_regime
        return RiskRegime.NORMAL

    def get_kelly_regime(self) -> KellyRegime:
        """Get current Kelly regime (convenience method)."""
        if self._current_state:
            return self._current_state.kelly_regime
        return KellyRegime.CALM

    def get_regime_adjustments(
        self, regime: Optional[MarketRegime] = None
    ) -> RegimeAdjustments:
        """
        Get parameter adjustments for a regime.

        Args:
            regime: Specific regime (if None, uses current).

        Returns:
            RegimeAdjustments for the regime.
        """
        if regime is None:
            regime = self.get_current_regime()

        return REGIME_ADJUSTMENTS.get(regime, DEFAULT_ADJUSTMENTS)

    def get_position_scale(self, market_id: Optional[str] = None) -> float:
        """
        Get position scale multiplier for current regime.

        Args:
            market_id: If provided, use market-specific regime.

        Returns:
            Position scale (0.0 to 1.0+).
        """
        if market_id:
            state = self.get_market_state(market_id)
            if state:
                return REGIME_ADJUSTMENTS.get(
                    state.market_regime, DEFAULT_ADJUSTMENTS
                ).position_scale

        return self.get_regime_adjustments().position_scale

    def get_kelly_fraction(self) -> float:
        """Get Kelly fraction for current regime."""
        return self.get_regime_adjustments().kelly_fraction

    def get_factor_weights(self) -> Dict[str, float]:
        """Get factor weights for current regime."""
        adj = self.get_regime_adjustments()
        return {
            "momentum": adj.momentum_weight,
            "liquidity": adj.liquidity_weight,
            "volatility": adj.volatility_weight,
        }

    def _apply_stability_filter(self, raw_state: RegimeState) -> RegimeState:
        """
        Apply stability filter to prevent regime whipsaw.

        Only confirms regime change after stability criteria are met.

        Args:
            raw_state: Raw detected regime state.

        Returns:
            Stable regime state.
        """
        now = datetime.now(timezone.utc)
        new_regime = raw_state.market_regime

        # If no current state, accept the new one
        if self._current_state is None:
            raw_state.stable_since = now
            return raw_state

        current_regime = self._current_state.market_regime

        # If regime matches current, reset candidate
        if new_regime == current_regime:
            self._candidate_regime = None
            self._candidate_start = None
            self._candidate_count = 0
            return self._current_state

        # If regime matches candidate, increment count
        if new_regime == self._candidate_regime:
            self._candidate_count += 1
        else:
            # New candidate
            self._candidate_regime = new_regime
            self._candidate_start = now
            self._candidate_count = 1

        # Check if candidate meets stability criteria
        if self._candidate_start:
            elapsed = (now - self._candidate_start).total_seconds() / 60.0
            stable = (
                self._candidate_count >= self.stability_count
                and elapsed >= self.stability_minutes
            )

            if stable:
                logger.info(
                    "regime_change_confirmed",
                    old_regime=current_regime.value,
                    new_regime=new_regime.value,
                    elapsed_minutes=round(elapsed, 1),
                    observations=self._candidate_count,
                )
                raw_state.stable_since = now
                self._candidate_regime = None
                self._candidate_start = None
                self._candidate_count = 0
                return raw_state

        # Keep current regime (candidate not stable yet)
        logger.debug(
            "regime_change_pending",
            current=current_regime.value,
            candidate=new_regime.value,
            count=self._candidate_count,
            required_count=self.stability_count,
        )
        return self._current_state

    def _map_to_risk_regime(
        self, market_regime: MarketRegime, volatility: float
    ) -> RiskRegime:
        """Map market regime and volatility to risk regime."""
        # Crisis conditions
        if market_regime == MarketRegime.CRISIS:
            return RiskRegime.CRISIS
        if volatility > 0.6:
            return RiskRegime.CRISIS

        # Stress conditions
        if market_regime == MarketRegime.STRESS:
            return RiskRegime.STRESS
        if volatility > 0.4:
            return RiskRegime.STRESS

        # Volatile conditions
        if market_regime in (MarketRegime.VOLATILE, MarketRegime.HIGH_VOLATILITY):
            return RiskRegime.VOLATILE
        if volatility > 0.2:
            return RiskRegime.VOLATILE

        # Elevated
        if market_regime == MarketRegime.TRENDING_VOLATILE:
            return RiskRegime.ELEVATED

        return RiskRegime.NORMAL

    def _map_to_kelly_regime(self, market_regime: MarketRegime) -> KellyRegime:
        """Map market regime to Kelly regime."""
        calm_regimes = {
            MarketRegime.STABLE,
            MarketRegime.NORMAL,
            MarketRegime.MEAN_REVERTING,
            MarketRegime.TRENDING,
            MarketRegime.LOW_VOLATILITY,
        }
        volatile_regimes = {
            MarketRegime.VOLATILE,
            MarketRegime.TRENDING_VOLATILE,
            MarketRegime.HIGH_VOLATILITY,
            MarketRegime.STRESS,
        }
        crisis_regimes = {
            MarketRegime.CRISIS,
        }

        if market_regime in crisis_regimes:
            return KellyRegime.CRISIS
        if market_regime in volatile_regimes:
            return KellyRegime.VOLATILE
        return KellyRegime.CALM

    def _risk_to_market_regime(self, risk_regime) -> MarketRegime:
        """Convert risk regime to market regime."""
        from polytrader.signals.polymarket.regime_detector import RiskMarketRegime

        mapping = {
            RiskMarketRegime.NORMAL: MarketRegime.NORMAL,
            RiskMarketRegime.VOLATILE: MarketRegime.VOLATILE,
            RiskMarketRegime.STRESS: MarketRegime.STRESS,
            RiskMarketRegime.CRISIS: MarketRegime.CRISIS,
        }
        return mapping.get(risk_regime, MarketRegime.NORMAL)


# Global instance (initialized lazily)
_regime_service: Optional[RegimeService] = None


def get_regime_service() -> Optional[RegimeService]:
    """Get the global regime service instance."""
    return _regime_service


def initialize_regime_service(
    database: Optional["Database"] = None,
    **kwargs,
) -> RegimeService:
    """
    Initialize the global regime service.

    Args:
        database: Database connection.
        **kwargs: Additional arguments for RegimeService.

    Returns:
        Initialized RegimeService.
    """
    global _regime_service
    _regime_service = RegimeService(database=database, **kwargs)
    logger.info("global_regime_service_initialized")
    return _regime_service
