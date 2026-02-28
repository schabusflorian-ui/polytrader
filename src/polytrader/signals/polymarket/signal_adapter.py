"""
Signal adapter layer for compatibility between UnifiedSignal and existing systems.

Provides conversion between UnifiedSignal and AggregatedSignal to maintain
backward compatibility with existing signal pipeline.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from polytrader.core.logging import get_logger
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal

# Forward reference to avoid circular import
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.signals.polymarket.unified_signals import UnifiedSignal

logger = get_logger(__name__)


class SignalAdapter:
    """Compatibility layer between UnifiedSignal and existing systems.
    
    This adapter enables the unified signals system to work alongside
    the existing signal pipeline without breaking changes.
    """

    @staticmethod
    def unified_to_aggregated(unified: "UnifiedSignal") -> AggregatedSignal:
        """Convert UnifiedSignal to AggregatedSignal for existing pipeline.
        
        Args:
            unified: UnifiedSignal to convert.
            
        Returns:
            AggregatedSignal compatible with existing pipeline.
        """
        # Map direction string to SignalDirection enum
        direction_map = {
            "BUY": SignalDirection.LONG,
            "SELL": SignalDirection.SHORT,
            "NEUTRAL": SignalDirection.NEUTRAL,
        }
        
        direction = direction_map.get(unified.direction, SignalDirection.NEUTRAL)
        
        # Extract contributing strategies (signal sources act as "strategies")
        contributing_strategies = list(unified.contributing_signals.keys())
        
        aggregated = AggregatedSignal(
            market_id=unified.market_id,
            outcome_id=unified.outcome_id,
            direction=direction,
            strength=unified.strength,
            confidence=unified.confidence,
            contributing_strategies=contributing_strategies,
            strategy_weights=unified.signal_weights,
        )
        
        logger.debug(
            "unified_signal_converted_to_aggregated",
            signal_id=unified.signal_id,
            market_id=unified.market_id,
            direction=unified.direction,
            quality=unified.signal_quality,
        )
        
        return aggregated
    
    @staticmethod
    def aggregated_to_unified(
        agg: AggregatedSignal,
        sources: Dict[str, float],
        signal_id: str,
        explanation: Optional[Dict[str, any]] = None,
    ) -> "UnifiedSignal":
        """Upgrade AggregatedSignal to UnifiedSignal.
        
        This is useful for backwards compatibility when existing code
        generates AggregatedSignals but we want to track them as UnifiedSignals.
        
        Args:
            agg: AggregatedSignal to upgrade.
            sources: Map of source_id to signal score.
            signal_id: Unique identifier for the signal.
            explanation: Optional explanation data.
            
        Returns:
            UnifiedSignal with enriched metadata.
        """
        from datetime import datetime, timedelta, timezone
        from polytrader.signals.polymarket.unified_signals import UnifiedSignal
        
        # Map SignalDirection enum to string
        direction_map = {
            SignalDirection.LONG: "BUY",
            SignalDirection.SHORT: "SELL",
            SignalDirection.NEUTRAL: "NEUTRAL",
        }
        
        direction = direction_map.get(agg.direction, "NEUTRAL")
        
        # Generate basic explanation if not provided
        if explanation is None:
            explanation = {
                "primary": f"Aggregated from {len(agg.contributing_strategies)} strategies",
                "supporting": [
                    f"{strat}: weight {agg.strategy_weights.get(strat, 0.0):.2f}"
                    for strat in agg.contributing_strategies[:3]
                ],
                "contrary": [],
            }
        
        unified = UnifiedSignal(
            signal_id=signal_id,
            market_id=agg.market_id,
            outcome_id=agg.outcome_id,
            timestamp=datetime.now(timezone.utc),
            direction=direction,
            strength=agg.strength,
            confidence=agg.confidence,
            contributing_signals=sources,
            signal_weights=agg.strategy_weights,
            signal_age=0.0,  # Fresh signal
            is_stale=False,
            expected_edge=0.0,  # Unknown without calculation
            risk_score=0.5,  # Medium risk default
            time_horizon="short_term",
            primary_reason=explanation.get("primary", "Unknown"),
            supporting_reasons=explanation.get("supporting", []),
            contrary_signals=explanation.get("contrary", []),
            signal_quality="medium",  # Default quality
            recommended_position_size=0.0,  # Will be calculated by bet sizing
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        
        logger.debug(
            "aggregated_signal_upgraded_to_unified",
            signal_id=signal_id,
            market_id=agg.market_id,
            sources=len(sources),
        )
        
        return unified
