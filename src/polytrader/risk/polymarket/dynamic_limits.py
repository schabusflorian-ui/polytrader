"""
Regime-Aware Dynamic Limits.

Adjusts risk limits based on market volatility and regime detection.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.risk_policy import RiskPolicy, RiskPolicyManager

logger = get_logger(__name__)


class MarketRegime(str, Enum):
    """Market regime classification."""

    NORMAL = "normal"
    """Normal market conditions."""

    VOLATILE = "volatile"
    """Elevated volatility."""

    STRESS = "stress"
    """Market stress conditions."""

    CRISIS = "crisis"
    """Market crisis conditions."""


@dataclass
class RegimeMetrics:
    """Market regime metrics."""

    regime: MarketRegime
    """Current regime."""

    volatility: float
    """Current volatility (0.0 to 1.0)."""

    stress_score: float
    """Stress score (0.0 to 1.0, higher = more stress)."""

    confidence: float
    """Regime classification confidence (0.0 to 1.0)."""


class RegimeDetector:
    """Detect market regimes for dynamic risk adjustment.

    Uses volatility and market conditions to classify regimes.
    """

    def __init__(
        self,
        volatility_threshold_normal: float = 0.2,
        volatility_threshold_volatile: float = 0.4,
        volatility_threshold_stress: float = 0.6,
        stress_window_days: int = 7,
    ):
        """Initialize regime detector.

        Args:
            volatility_threshold_normal: Volatility threshold for normal regime.
            volatility_threshold_volatile: Volatility threshold for volatile regime.
            volatility_threshold_stress: Volatility threshold for stress regime.
            stress_window_days: Days to look back for stress calculation.
        """
        self.volatility_threshold_normal = volatility_threshold_normal
        self.volatility_threshold_volatile = volatility_threshold_volatile
        self.volatility_threshold_stress = volatility_threshold_stress
        self.stress_window_days = stress_window_days

    def detect_regime(
        self,
        current_volatility: Optional[float] = None,
        historical_volatility: Optional[list[float]] = None,
    ) -> RegimeMetrics:
        """Detect current market regime.

        Args:
            current_volatility: Current volatility (0.0 to 1.0).
            historical_volatility: Historical volatility series.

        Returns:
            RegimeMetrics with regime classification.
        """
        if current_volatility is None:
            # Default to normal if no data
            return RegimeMetrics(
                regime=MarketRegime.NORMAL,
                volatility=0.2,
                stress_score=0.0,
                confidence=0.5,
            )

        # Classify regime based on volatility
        if current_volatility >= self.volatility_threshold_stress:
            regime = MarketRegime.CRISIS
        elif current_volatility >= self.volatility_threshold_volatile:
            regime = MarketRegime.STRESS
        elif current_volatility >= self.volatility_threshold_normal:
            regime = MarketRegime.VOLATILE
        else:
            regime = MarketRegime.NORMAL

        # Calculate stress score (0.0 to 1.0)
        if historical_volatility:
            avg_volatility = sum(historical_volatility) / len(historical_volatility)
            stress_score = min(1.0, current_volatility / max(avg_volatility, 0.1))
        else:
            stress_score = current_volatility

        # Calculate confidence (higher if volatility is well above/below thresholds)
        if regime == MarketRegime.NORMAL:
            confidence = 1.0 - min(1.0, current_volatility / self.volatility_threshold_normal)
        elif regime == MarketRegime.CRISIS:
            confidence = min(1.0, (current_volatility - self.volatility_threshold_stress) / 0.2)
        else:
            confidence = 0.7  # Medium confidence for intermediate regimes

        return RegimeMetrics(
            regime=regime,
            volatility=current_volatility,
            stress_score=stress_score,
            confidence=confidence,
        )


class DynamicLimitAdjuster:
    """Adjust risk limits based on market regime.

    Scales limits down during volatile/stress periods.
    """

    def __init__(
        self,
        policy_manager: Optional[RiskPolicyManager] = None,
        regime_detector: Optional[RegimeDetector] = None,
    ):
        """Initialize dynamic limit adjuster.

        Args:
            policy_manager: Risk policy manager (creates default if None).
            regime_detector: Regime detector (creates default if None).
        """
        self.policy_manager = policy_manager or RiskPolicyManager()
        self.regime_detector = regime_detector or RegimeDetector()

    def get_adjusted_limits(
        self,
        base_policy: Optional[RiskPolicy] = None,
        regime: Optional[MarketRegime] = None,
        volatility: Optional[float] = None,
    ) -> RiskPolicy:
        """Get adjusted limits based on regime.

        Args:
            base_policy: Base risk policy (uses active policy if None).
            regime: Market regime (detects if None).
            volatility: Current volatility (for regime detection).

        Returns:
            Adjusted RiskPolicy.
        """
        if base_policy is None:
            base_policy = self.policy_manager.get_active_policy()

        # Detect regime if not provided
        if regime is None:
            regime_metrics = self.regime_detector.detect_regime(current_volatility=volatility)
            regime = regime_metrics.regime

        # Scaling factors based on regime
        scaling_factors = {
            MarketRegime.NORMAL: 1.0,  # 100% of base limits
            MarketRegime.VOLATILE: 0.75,  # 75% of base limits
            MarketRegime.STRESS: 0.5,  # 50% of base limits
            MarketRegime.CRISIS: 0.25,  # 25% of base limits
        }

        scale = scaling_factors.get(regime, 1.0)

        # Create adjusted policy
        adjusted_policy = RiskPolicy(
            max_portfolio_exposure=base_policy.max_portfolio_exposure * Decimal(str(scale)),
            max_drawdown_threshold=base_policy.max_drawdown_threshold * scale,
            max_leverage=base_policy.max_leverage * scale,
            max_position_size=base_policy.max_position_size * Decimal(str(scale)),
            max_position_per_market=base_policy.max_position_per_market * Decimal(str(scale)),
            risk_per_trade=base_policy.risk_per_trade * scale,
            max_category_exposure=base_policy.max_category_exposure * Decimal(str(scale)),
            category_limits={
                category: limit * Decimal(str(scale))
                for category, limit in base_policy.category_limits.items()
            },
            min_time_to_resolution=base_policy.min_time_to_resolution,
            max_time_decay_risk=base_policy.max_time_decay_risk * scale,
            min_liquidity_requirement=base_policy.min_liquidity_requirement,
            max_liquidity_utilization=base_policy.max_liquidity_utilization * scale,
            max_correlation_exposure=base_policy.max_correlation_exposure * scale,
            correlation_threshold=base_policy.correlation_threshold,
            min_account_equity=base_policy.min_account_equity,
            policy_id=f"{base_policy.policy_id}_adjusted_{regime.value}",
            version=base_policy.version,
            enabled=base_policy.enabled,
        )

        logger.debug(
            "limits_adjusted_for_regime",
            regime=regime.value,
            scale=scale,
            max_exposure=str(adjusted_policy.max_portfolio_exposure),
        )

        return adjusted_policy

    def should_reduce_exposure(self, regime: MarketRegime) -> bool:
        """Check if exposure should be reduced based on regime.

        Args:
            regime: Market regime.

        Returns:
            True if exposure should be reduced.
        """
        return regime in [MarketRegime.VOLATILE, MarketRegime.STRESS, MarketRegime.CRISIS]

