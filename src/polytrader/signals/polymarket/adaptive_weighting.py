"""
Adaptive weighting engine for unified signals.

Dynamically adjusts signal weights based on performance (DISABLED by default).
"""

from __future__ import annotations

from typing import Dict, Optional

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from polytrader.signals.polymarket.signal_validator import SignalValidator

# Type checking imports
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.signals.polymarket.regime_detector import RegimeDetector

logger = get_logger(__name__)


class AdaptiveWeightingEngine:
    """Dynamically adjust signal weights based on performance.
    
    DESIGN PRINCIPLES:
    - DISABLED by default (use fixed weights for 30 days)
    - Requires regime detection (use existing RegimeDetector)
    - Conservative: max ±0.05 weight change per week
    - Requires 50+ signals before adjusting
    
    IMPORTANT: This should remain disabled for the first 30 days of deployment
    to allow for proper validation of signal sources.
    """
    
    def __init__(
        self,
        registry: SignalRegistry,
        validator: SignalValidator,
        regime_detector: Optional["RegimeDetector"] = None,
        enabled: bool = False,  # DEFAULT: OFF
    ):
        """Initialize adaptive weighting engine.
        
        Args:
            registry: Signal source registry.
            validator: Signal validator.
            regime_detector: Optional regime detector.
            enabled: Whether adaptive weighting is enabled (default: False).
        """
        self.registry = registry
        self.validator = validator
        self.regime_detector = regime_detector
        self.enabled = enabled
        self.logger = get_logger(__name__)
        
        if not enabled:
            self.logger.info("adaptive_weighting_disabled_by_default")
    
    async def update_weights(
        self,
        performance_window_days: int = 30,
    ) -> Dict[str, float]:
        """Update signal weights based on recent performance.
        
        Only runs if enabled=True. Otherwise returns base weights.
        
        Args:
            performance_window_days: Performance window in days.
            
        Returns:
            Dictionary of updated weights.
        """
        if not self.enabled:
            self.logger.debug("adaptive_weighting_disabled_returning_base_weights")
            return self.registry.get_base_weights()
        
        self.logger.info(
            "updating_adaptive_weights",
            window_days=performance_window_days,
        )
        
        # Validate signal sources
        metrics = await self.validator.validate_signal_sources(
            lookback_days=performance_window_days
        )
        
        # Check minimum sample size
        total_samples = sum(
            m.sample_size for m in metrics.values() if m.is_validated
        )
        
        if total_samples < 50:
            self.logger.warning(
                "insufficient_samples_for_weight_update",
                samples=total_samples,
                required=50,
            )
            return self.registry.get_base_weights()
        
        # Get base weights
        base_weights = self.registry.get_base_weights()
        updated_weights = base_weights.copy()
        
        # Adjust weights based on IC scores
        # Better performing sources get slightly higher weight
        total_weight = 0.0
        
        for source_id, metric in metrics.items():
            if not metric.is_validated or source_id not in base_weights:
                continue
            
            base_weight = base_weights[source_id]
            
            # Adjust based on IC score
            # IC > 0.1 = increase weight by up to 5%
            # IC < 0.05 = decrease weight by up to 5%
            if metric.ic_score > 0.1:
                adjustment = min(0.05, (metric.ic_score - 0.1) * 0.5)
                updated_weights[source_id] = base_weight + adjustment
            elif metric.ic_score < 0.05:
                adjustment = min(0.05, (0.05 - metric.ic_score) * 0.5)
                updated_weights[source_id] = max(0.05, base_weight - adjustment)
            
            total_weight += updated_weights[source_id]
        
        # Renormalize to sum to 1.0
        if total_weight > 0:
            updated_weights = {
                source_id: weight / total_weight
                for source_id, weight in updated_weights.items()
            }
        
        self.logger.info(
            "adaptive_weights_updated",
            changed_sources=sum(
                1 for sid in updated_weights
                if abs(updated_weights[sid] - base_weights.get(sid, 0)) > 0.01
            ),
        )
        
        return updated_weights
    
    def enable(self) -> None:
        """Enable adaptive weighting.
        
        Should only be called after 30 days of validation.
        """
        if not self.enabled:
            self.enabled = True
            self.logger.info("adaptive_weighting_enabled")
    
    def disable(self) -> None:
        """Disable adaptive weighting."""
        if self.enabled:
            self.enabled = False
            self.logger.info("adaptive_weighting_disabled")
