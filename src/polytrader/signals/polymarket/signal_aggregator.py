"""
Signal aggregator.

Combines signals from multiple strategies into final trading signals.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

logger = get_logger(__name__)


class AggregationMethod(str, Enum):
    """Signal aggregation method."""

    WEIGHTED_AVERAGE = "weighted_average"
    MAJORITY_VOTE = "majority_vote"
    MAX_CONFIDENCE = "max_confidence"
    CONSENSUS = "consensus"


@dataclass
class AggregatedSignal:
    """Aggregated signal from multiple strategies."""

    market_id: str
    """Market ID."""
    
    outcome_id: str
    """Outcome ID."""
    
    direction: SignalDirection
    """Aggregated signal direction."""
    
    strength: float
    """Aggregated signal strength [0.0, 1.0]."""
    
    confidence: float
    """Aggregated confidence [0.0, 1.0]."""
    
    contributing_strategies: list[str]
    """List of strategy names that contributed to this signal."""
    
    strategy_weights: dict[str, float]
    """Weight of each contributing strategy."""


class SignalAggregator:
    """Aggregate signals from multiple strategies.
    
    Combines signals from different strategies into final trading signals
    using various aggregation methods.
    """

    def __init__(self, method: AggregationMethod = AggregationMethod.WEIGHTED_AVERAGE):
        """Initialize aggregator.
        
        Args:
            method: Aggregation method to use.
        """
        self.method = method

    def aggregate(
        self,
        results: list[StrategyResult],
        min_confidence: float = 0.5,
    ) -> list[AggregatedSignal]:
        """Combine multiple strategy signals into final signals.
        
        Args:
            results: List of strategy results.
            min_confidence: Minimum confidence threshold for aggregated signal.
        
        Returns:
            List of aggregated signals.
        """
        if not results:
            return []
        
        # Group signals by market_id + outcome_id
        signal_groups: dict[tuple[str, str], list[tuple[Signal, StrategyResult]]] = {}
        
        for result in results:
            for signal in result.signals:
                if not signal.is_actionable():
                    continue
                
                key = (signal.market_id or "", signal.outcome_id or "")
                if key not in signal_groups:
                    signal_groups[key] = []
                signal_groups[key].append((signal, result))
        
        # Aggregate each group
        aggregated_signals = []
        
        for (market_id, outcome_id), signal_group in signal_groups.items():
            aggregated = self._aggregate_group(
                market_id, outcome_id, signal_group, min_confidence
            )
            if aggregated:
                aggregated_signals.append(aggregated)
        
        logger.debug(
            "signals_aggregated",
            input_results=len(results),
            output_signals=len(aggregated_signals),
            method=self.method.value,
        )
        
        return aggregated_signals

    def _aggregate_group(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
    ) -> Optional[AggregatedSignal]:
        """Aggregate a group of signals for the same market/outcome.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal_group: List of (signal, result) tuples.
            min_confidence: Minimum confidence threshold.
        
        Returns:
            Aggregated signal or None if below threshold.
        """
        if self.method == AggregationMethod.WEIGHTED_AVERAGE:
            return self._weighted_average(market_id, outcome_id, signal_group, min_confidence)
        elif self.method == AggregationMethod.MAJORITY_VOTE:
            return self._majority_vote(market_id, outcome_id, signal_group, min_confidence)
        elif self.method == AggregationMethod.MAX_CONFIDENCE:
            return self._max_confidence(market_id, outcome_id, signal_group, min_confidence)
        elif self.method == AggregationMethod.CONSENSUS:
            return self._consensus(market_id, outcome_id, signal_group, min_confidence)
        else:
            raise ValueError(f"Unknown aggregation method: {self.method}")

    def _weighted_average(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
    ) -> Optional[AggregatedSignal]:
        """Weighted average aggregation.
        
        Weights signals by strategy confidence.
        """
        if not signal_group:
            return None
        
        # Calculate weighted averages
        total_weight = 0.0
        weighted_direction = 0.0
        weighted_strength = 0.0
        weighted_confidence = 0.0
        contributing_strategies = []
        strategy_weights = {}
        
        for signal, result in signal_group:
            weight = result.confidence
            total_weight += weight
            
            # Direction: 1 for LONG, -1 for SHORT
            direction_value = 1.0 if signal.direction == SignalDirection.LONG else -1.0
            weighted_direction += direction_value * weight
            weighted_strength += signal.strength * weight
            weighted_confidence += result.confidence * weight
            
            contributing_strategies.append(result.strategy_name)
            strategy_weights[result.strategy_name] = weight
        
        if total_weight == 0:
            return None
        
        # Normalize
        avg_direction = weighted_direction / total_weight
        avg_strength = weighted_strength / total_weight
        avg_confidence = weighted_confidence / total_weight
        
        # Check threshold
        if avg_confidence < min_confidence:
            return None
        
        # Determine direction
        if avg_direction > 0.1:
            direction = SignalDirection.LONG
        elif avg_direction < -0.1:
            direction = SignalDirection.SHORT
        else:
            direction = SignalDirection.NEUTRAL
        
        if direction == SignalDirection.NEUTRAL:
            return None
        
        return AggregatedSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            strength=min(1.0, avg_strength),
            confidence=avg_confidence,
            contributing_strategies=contributing_strategies,
            strategy_weights=strategy_weights,
        )

    def _majority_vote(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
    ) -> Optional[AggregatedSignal]:
        """Majority vote aggregation.
        
        Takes the direction that most strategies agree on.
        """
        if not signal_group:
            return None
        
        long_count = 0
        short_count = 0
        total_confidence = 0.0
        contributing_strategies = []
        
        for signal, result in signal_group:
            if signal.direction == SignalDirection.LONG:
                long_count += 1
            elif signal.direction == SignalDirection.SHORT:
                short_count += 1
            total_confidence += result.confidence
            contributing_strategies.append(result.strategy_name)
        
        avg_confidence = total_confidence / len(signal_group)
        
        if avg_confidence < min_confidence:
            return None
        
        # Determine direction by majority
        if long_count > short_count:
            direction = SignalDirection.LONG
            strength = long_count / len(signal_group)
        elif short_count > long_count:
            direction = SignalDirection.SHORT
            strength = short_count / len(signal_group)
        else:
            return None  # No clear majority
        
        return AggregatedSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            strength=strength,
            confidence=avg_confidence,
            contributing_strategies=contributing_strategies,
            strategy_weights={},
        )

    def _max_confidence(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
    ) -> Optional[AggregatedSignal]:
        """Max confidence aggregation.
        
        Takes the signal from the strategy with highest confidence.
        """
        if not signal_group:
            return None
        
        # Find signal with max confidence
        best_signal, best_result = max(
            signal_group, key=lambda x: x[1].confidence
        )
        
        if best_result.confidence < min_confidence:
            return None
        
        return AggregatedSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=best_signal.direction,
            strength=best_signal.strength,
            confidence=best_result.confidence,
            contributing_strategies=[best_result.strategy_name],
            strategy_weights={best_result.strategy_name: 1.0},
        )

    def _consensus(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
    ) -> Optional[AggregatedSignal]:
        """Consensus aggregation.
        
        Only returns signal if all strategies agree on direction.
        """
        if not signal_group:
            return None
        
        # Check if all agree on direction
        directions = [signal.direction for signal, _ in signal_group]
        if len(set(directions)) > 1:
            return None  # No consensus
        
        direction = directions[0]
        if direction == SignalDirection.NEUTRAL:
            return None
        
        # Average confidence
        avg_confidence = sum(
            result.confidence for _, result in signal_group
        ) / len(signal_group)
        
        if avg_confidence < min_confidence:
            return None
        
        avg_strength = sum(
            signal.strength for signal, _ in signal_group
        ) / len(signal_group)
        
        contributing_strategies = [
            result.strategy_name for _, result in signal_group
        ]
        
        return AggregatedSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=direction,
            strength=avg_strength,
            confidence=avg_confidence,
            contributing_strategies=contributing_strategies,
            strategy_weights={},
        )
