"""
Fractional Kelly scaling with adaptive adjustments.

Applies fractional Kelly with dynamic adjustments based on uncertainty,
drawdown, and confidence.
"""

from __future__ import annotations

from decimal import Decimal

from polytrader.core.logging import get_logger
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.models import ActiveBet

logger = get_logger(__name__)


class FractionalKellyScaler:
    """Apply fractional Kelly with adaptive scaling.
    
    Reduces Kelly fractions based on:
    - Base fractional Kelly (e.g., 0.5 = half Kelly)
    - Estimation uncertainty
    - Current drawdown
    - Strategy confidence
    """

    def __init__(self, config: KellyConfig):
        """Initialize scaler.
        
        Args:
            config: Kelly configuration.
        """
        self.config = config

    def scale_kelly_fraction(
        self,
        kelly_fraction: float,
        uncertainty: float,
        strategy_confidence: float,
        current_drawdown: float = 0.0,
    ) -> float:
        """Scale Kelly fraction with adaptive adjustments.
        
        Formula: f_adjusted = k_base * f_kelly * f_uncertainty * f_drawdown * f_confidence
        
        Args:
            kelly_fraction: Full Kelly fraction [0.0, 1.0].
            uncertainty: Uncertainty in probability estimate [0.0, 1.0].
            strategy_confidence: Strategy confidence [0.0, 1.0].
            current_drawdown: Current drawdown as fraction [0.0, 1.0].
        
        Returns:
            Scaled Kelly fraction [0.0, 1.0].
        """
        if kelly_fraction <= 0:
            return 0.0
        
        # Base fractional Kelly
        scaled = kelly_fraction * self.config.base_fraction
        
        # Uncertainty adjustment
        uncertainty_factor = self._uncertainty_factor(uncertainty, kelly_fraction)
        scaled *= uncertainty_factor
        
        # Drawdown adjustment
        if self.config.drawdown_adjustment_enabled:
            drawdown_factor = self._drawdown_factor(current_drawdown)
            scaled *= drawdown_factor
        
        # Confidence adjustment
        confidence_factor = strategy_confidence
        scaled *= confidence_factor
        
        # Clamp to valid range
        scaled = max(0.0, min(1.0, scaled))
        
        logger.debug(
            "kelly_fraction_scaled",
            original_fraction=kelly_fraction,
            scaled_fraction=scaled,
            base_fraction=self.config.base_fraction,
            uncertainty_factor=uncertainty_factor,
            drawdown_factor=drawdown_factor if self.config.drawdown_adjustment_enabled else 1.0,
            confidence_factor=confidence_factor,
        )
        
        return scaled

    def scale_bet(
        self,
        bet: ActiveBet,
        kelly_fraction: float,
        current_drawdown: float = 0.0,
    ) -> float:
        """Scale Kelly fraction for a specific bet.
        
        Args:
            bet: Active bet.
            kelly_fraction: Full Kelly fraction.
            current_drawdown: Current drawdown.
        
        Returns:
            Scaled Kelly fraction.
        """
        return self.scale_kelly_fraction(
            kelly_fraction=kelly_fraction,
            uncertainty=bet.uncertainty,
            strategy_confidence=bet.strategy_confidence,
            current_drawdown=current_drawdown,
        )

    def _uncertainty_factor(self, uncertainty: float, probability: float) -> float:
        """Calculate uncertainty adjustment factor.
        
        Higher uncertainty reduces the Kelly fraction.
        
        Formula: f_uncertainty = 1 / (1 + σ_p / p)
        
        Args:
            uncertainty: Uncertainty (σ_p) [0.0, 1.0].
            probability: Probability estimate [0.0, 1.0].
        
        Returns:
            Uncertainty factor [0.0, 1.0].
        """
        if probability <= 0:
            return 0.0
        
        # Avoid division by zero
        if uncertainty <= 0:
            return 1.0
        
        # Normalize uncertainty relative to probability
        relative_uncertainty = uncertainty / probability
        
        # Shrinkage factor: 1 / (1 + relative_uncertainty * shrinkage_factor)
        factor = 1.0 / (
            1.0 + relative_uncertainty * self.config.uncertainty_shrinkage_factor
        )
        
        return max(0.0, min(1.0, factor))

    def _drawdown_factor(self, current_drawdown: float) -> float:
        """Calculate drawdown adjustment factor.
        
        Reduces position sizes during drawdowns to preserve capital.
        
        Formula: f_drawdown = max(0.5, 1 - drawdown / max_drawdown)
        
        Args:
            current_drawdown: Current drawdown [0.0, 1.0].
        
        Returns:
            Drawdown factor [0.0, 1.0].
        """
        if not self.config.drawdown_adjustment_enabled:
            return 1.0
        
        if current_drawdown <= 0:
            return 1.0
        
        max_dd = self.config.max_drawdown_threshold
        
        if max_dd <= 0:
            return 1.0
        
        # Linear reduction: factor = 1 - (drawdown / max_drawdown)
        # Minimum factor of 0.5 to avoid over-reduction
        factor = max(0.5, 1.0 - (current_drawdown / max_dd))
        
        return max(0.0, min(1.0, factor))

    def calculate_current_drawdown(
        self, peak_equity: Decimal, current_equity: Decimal
    ) -> float:
        """Calculate current drawdown from peak.
        
        Args:
            peak_equity: Peak equity value.
            current_equity: Current equity value.
        
        Returns:
            Drawdown as fraction [0.0, 1.0].
        """
        if peak_equity <= 0:
            return 0.0
        
        drawdown = float((peak_equity - current_equity) / peak_equity)
        return max(0.0, min(1.0, drawdown))
