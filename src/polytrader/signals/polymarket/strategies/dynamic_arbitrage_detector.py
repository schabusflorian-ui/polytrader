"""
Dynamic arbitrage detection with volatility-adjusted thresholds.

Adapts detection sensitivity to market conditions:
- Low volatility: Tight thresholds (0.3-0.5%)
- Normal volatility: Standard thresholds (1.0-2.0%)
- High volatility: Wide thresholds (1.5-3.0%)
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.volatility_regime_detector import (
    VolatilityRegime,
    VolatilityRegimeDetector,
)

logger = get_logger(__name__)


class DynamicArbitrageDetector:
    """
    Volatility-adjusted arbitrage detection with regime awareness.
    
    Key insight: Fixed thresholds are suboptimal.
    - In low volatility: Tight spreads → catch 0.3-0.5% opportunities
    - In high volatility: Wide spreads → require 1.5-3.0% to avoid noise
    
    Uses Z-score normalization:
        threshold = base_threshold * volatility_adjustment
    
    Example:
        ```python
        detector = DynamicArbitrageDetector(
            base_threshold=Decimal("0.015"),  # 1.5% base
        )
        
        # Calculate dynamic threshold
        threshold = detector.calculate_dynamic_threshold(
            market_id="market_123",
            price_history=[0.52, 0.51, 0.53, 0.52, 0.54],
            liquidity=Decimal("50000"),
        )
        
        # threshold might be 0.9% in low vol, 2.5% in high vol
        ```
    """
    
    def __init__(
        self,
        base_threshold: Decimal = Decimal("0.015"),  # 1.5% base
        min_threshold: Decimal = Decimal("0.003"),  # 0.3% minimum
        max_threshold: Decimal = Decimal("0.05"),  # 5.0% maximum
        lookback_hours: int = 24,
    ):
        """
        Initialize dynamic detector.
        
        Args:
            base_threshold: Base arbitrage threshold (1.5% default).
            min_threshold: Minimum threshold (0.3% default).
            max_threshold: Maximum threshold (5.0% default).
            lookback_hours: Hours of history for volatility calculation.
        """
        self.base_threshold = base_threshold
        self.min_threshold = min_threshold
        self.max_threshold = max_threshold
        self.lookback_hours = lookback_hours
        self.regime_detector = VolatilityRegimeDetector()
    
    def calculate_dynamic_threshold(
        self,
        market_id: str,
        price_history: list[float],
        spread_history: Optional[list[float]] = None,
        liquidity: Optional[Decimal] = None,
    ) -> Decimal:
        """
        Calculate volatility-adjusted arbitrage threshold.
        
        Strategy:
        1. Detect volatility regime
        2. Calculate noise floor (minimum detectable arbitrage)
        3. Adjust threshold based on regime
        
        Args:
            market_id: Market identifier for logging.
            price_history: Recent price observations.
            spread_history: Recent spread observations (optional).
            liquidity: Current liquidity (optional).
        
        Returns:
            Dynamic threshold adjusted for market conditions.
        """
        # Detect regime
        regime_metrics = self.regime_detector.detect_regime(
            price_history=price_history,
            spread_history=spread_history,
            liquidity=liquidity,
        )
        
        # Get regime adjustments
        adjustments = self.regime_detector.get_regime_adjustments(regime_metrics.regime)
        
        # Calculate base threshold with regime adjustment
        adjusted_threshold = self.base_threshold * adjustments.threshold_multiplier
        
        # Calculate noise floor (minimum detectable arbitrage)
        noise_floor = self._estimate_market_noise(price_history)
        
        # Calculate volatility-based threshold
        volatility = self._calculate_rolling_volatility(price_history)
        volatility_threshold = Decimal(str(volatility * 1.5))  # 1.5x volatility
        
        # Final threshold: max of (adjusted_base, 2x noise_floor, volatility_threshold)
        # Bounded by [min_threshold, max_threshold]
        threshold = max(
            adjusted_threshold,
            noise_floor * Decimal("2.0"),  # 2x noise floor
            volatility_threshold,
        )
        
        threshold = min(self.max_threshold, max(self.min_threshold, threshold))
        
        logger.debug(
            "dynamic_threshold_calculated",
            market_id=market_id,
            regime=regime_metrics.regime.value,
            base_threshold=str(self.base_threshold),
            adjusted_threshold=str(adjusted_threshold),
            noise_floor=str(noise_floor),
            volatility=f"{volatility:.4f}",
            final_threshold=str(threshold),
            regime_confidence=f"{regime_metrics.confidence:.2f}",
        )
        
        return threshold
    
    def _estimate_market_noise(self, price_history: list[float]) -> Decimal:
        """
        Estimate market noise floor (minimum detectable arbitrage).
        
        Noise comes from:
        - Bid-ask spread
        - Price discretization (tick size)
        - Random walk component
        
        Args:
            price_history: Recent price observations.
        
        Returns:
            Estimated noise floor as Decimal.
        """
        if len(price_history) < 3:
            return Decimal("0.005")  # Default 0.5%
        
        prices = np.array(price_history)
        
        # Calculate high-frequency changes (noise proxy)
        changes = np.abs(np.diff(prices))
        
        if len(changes) == 0:
            return Decimal("0.005")
        
        # Median absolute deviation (robust to outliers)
        median_change = np.median(changes)
        
        # Noise floor: 2x median change
        noise_floor = Decimal(str(median_change * 2.0))
        
        # Bounded by reasonable values
        noise_floor = min(Decimal("0.02"), max(Decimal("0.001"), noise_floor))
        
        return noise_floor
    
    def _calculate_rolling_volatility(
        self,
        price_history: list[float],
        lookback: int = 10,
    ) -> float:
        """
        Calculate rolling volatility (standard deviation of returns).
        
        Args:
            price_history: Recent price observations.
            lookback: Number of periods for rolling window.
        
        Returns:
            Rolling volatility as float.
        """
        if len(price_history) < 2:
            return 0.01  # Default 1% volatility
        
        prices = np.array(price_history)
        
        # Calculate returns
        returns = np.diff(prices) / prices[:-1]
        
        if len(returns) == 0:
            return 0.01
        
        # Rolling volatility (recent period)
        recent_returns = returns[-min(lookback, len(returns)):]
        volatility = float(np.std(recent_returns))
        
        # Annualize if needed (for sub-hour data)
        # For simplicity, use raw volatility
        
        return max(0.001, volatility)  # Minimum 0.1%
    
    def should_trade_in_regime(
        self,
        price_history: list[float],
        spread_history: Optional[list[float]] = None,
        liquidity: Optional[Decimal] = None,
    ) -> tuple[bool, str]:
        """
        Determine if trading should occur in current regime.
        
        Args:
            price_history: Recent price observations.
            spread_history: Recent spread observations (optional).
            liquidity: Current liquidity (optional).
        
        Returns:
            (should_trade, reason) tuple.
        """
        regime_metrics = self.regime_detector.detect_regime(
            price_history=price_history,
            spread_history=spread_history,
            liquidity=liquidity,
        )
        
        adjustments = self.regime_detector.get_regime_adjustments(regime_metrics.regime)
        
        if not adjustments.enabled:
            return False, f"regime_{regime_metrics.regime.value}_disabled"
        
        # Additional checks for crisis conditions
        if regime_metrics.regime == VolatilityRegime.CRISIS:
            return False, "crisis_regime"
        
        # Check liquidity score
        if regime_metrics.liquidity_score < 0.2:
            return False, "insufficient_liquidity"
        
        return True, "regime_acceptable"
