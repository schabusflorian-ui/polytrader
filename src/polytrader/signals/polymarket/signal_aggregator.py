"""
Signal aggregator.

Combines signals from multiple strategies into final trading signals.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger
from polytrader.core.models import Signal
from polytrader.core.types import SignalDirection
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult

# TYPE_CHECKING import to avoid circular dependency
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.signals.polymarket.orderbook_analyzer import OrderbookSignals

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

    fair_value: Optional[float] = None
    """Confidence-weighted average of contributing strategies' fair value estimates."""


def _extract_fair_value(signal: Signal) -> Optional[float]:
    """Extract fair_value from signal metadata, returning None if absent or invalid."""
    fv = signal.metadata.get("fair_value") if signal.metadata else None
    if fv is None:
        return None
    try:
        return float(fv)
    except (ValueError, TypeError):
        return None


class SignalAggregator:
    """Aggregate signals from multiple strategies.
    
    Combines signals from different strategies into final trading signals
    using various aggregation methods.
    """

    def __init__(
        self,
        method: AggregationMethod = AggregationMethod.WEIGHTED_AVERAGE,
        orderbook_weight: float = 0.15,
        settings = None,
    ):
        """Initialize aggregator.

        Args:
            method: Aggregation method to use.
            orderbook_weight: Weight for orderbook signals in aggregation (default 0.15).
            settings: Settings instance (defaults to get_settings()).
        """
        self.method = method
        self.orderbook_weight = orderbook_weight
        self.settings = settings or get_settings()

    def aggregate(
        self,
        results: list[StrategyResult],
        min_confidence: Optional[float] = None,
        orderbook_signals: Optional[dict[tuple[str, str], "OrderbookSignals"]] = None,
        strategy_weights: Optional[dict[str, float]] = None,
        direction_threshold: float = 0.1,
    ) -> list[AggregatedSignal]:
        """Combine multiple strategy signals into final signals.

        Args:
            results: List of strategy results.
            min_confidence: Minimum confidence threshold for aggregated signal (defaults to config value).
            orderbook_signals: Optional orderbook signals keyed by (market_id, outcome_id).
            strategy_weights: Optional per-strategy weight multipliers from the
                affinity matrix.  When provided, each strategy's confidence is
                multiplied by its weight before aggregation.  Strategies not
                in the dict use a multiplier of 1.0 (no adjustment).
            direction_threshold: Minimum |avg_direction| to classify as LONG/SHORT.
                Values below this become NEUTRAL and are dropped. Default 0.1.

        Returns:
            List of aggregated signals.
        """
        if not results:
            return []

        # Use config value if not provided
        threshold = min_confidence if min_confidence is not None else self.settings.signal_aggregation_min_confidence
        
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
                market_id, outcome_id, signal_group, threshold,
                strategy_weights=strategy_weights,
                direction_threshold=direction_threshold,
            )
            
            # Enhance with orderbook signals if available
            if aggregated and orderbook_signals:
                key = (market_id, outcome_id)
                if key in orderbook_signals:
                    aggregated = self._enhance_with_orderbook(
                        aggregated, orderbook_signals[key]
                    )
            
            if aggregated:
                aggregated_signals.append(aggregated)
        
        # Downgraded to DEBUG - called frequently per market, operational not business-critical
        logger.debug(
            "signals_aggregated",
            input_results=len(results),
            input_signals=sum(len(r.signals) for r in results if r.signals),
            output_signals=len(aggregated_signals),
            method=self.method.value,
            orderbook_enhanced=orderbook_signals is not None,
            min_confidence=threshold,
        )
        
        return aggregated_signals

    def _aggregate_group(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
        strategy_weights: Optional[dict[str, float]] = None,
        direction_threshold: float = 0.1,
    ) -> Optional[AggregatedSignal]:
        """Aggregate a group of signals for the same market/outcome.

        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            signal_group: List of (signal, result) tuples.
            min_confidence: Minimum confidence threshold.
            strategy_weights: Optional per-strategy weight multipliers.
            direction_threshold: Minimum |avg_direction| for LONG/SHORT.

        Returns:
            Aggregated signal or None if below threshold.
        """
        if self.method == AggregationMethod.WEIGHTED_AVERAGE:
            return self._weighted_average(
                market_id, outcome_id, signal_group, min_confidence,
                strategy_weights=strategy_weights,
                direction_threshold=direction_threshold,
            )
        elif self.method == AggregationMethod.MAJORITY_VOTE:
            return self._majority_vote(market_id, outcome_id, signal_group, min_confidence)
        elif self.method == AggregationMethod.MAX_CONFIDENCE:
            return self._max_confidence(
                market_id, outcome_id, signal_group, min_confidence,
                strategy_weights=strategy_weights,
            )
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
        strategy_weights: Optional[dict[str, float]] = None,
        direction_threshold: float = 0.1,
    ) -> Optional[AggregatedSignal]:
        """Weighted average aggregation.

        Weights signals by strategy confidence, optionally scaled by
        affinity-derived weight multipliers.  When ``strategy_weights``
        is provided, each strategy's effective weight becomes::

            weight = result.confidence * strategy_weights.get(name, 1.0)

        This means strategies with proven edge in the current market
        category/regime contribute more to the aggregated signal.

        Args:
            direction_threshold: Minimum |avg_direction| to classify as
                LONG or SHORT.  Lower values allow weaker directional
                consensus to pass.  Default 0.1.
        """
        if not signal_group:
            return None

        # Calculate weighted averages
        total_weight = 0.0
        weighted_direction = 0.0
        weighted_strength = 0.0
        weighted_confidence = 0.0
        weighted_fair_value = 0.0
        fair_value_weight = 0.0
        contributing_strategies = []
        effective_weights = {}

        for signal, result in signal_group:
            # Base weight is the strategy's self-reported confidence.
            # Multiply by affinity-derived weight when available.
            affinity_mult = 1.0
            if strategy_weights:
                affinity_mult = strategy_weights.get(result.strategy_name, 1.0)
            weight = result.confidence * affinity_mult
            total_weight += weight

            # Direction: 1 for LONG, -1 for SHORT
            direction_value = 1.0 if signal.direction == SignalDirection.LONG else -1.0
            weighted_direction += direction_value * weight
            weighted_strength += signal.strength * weight
            weighted_confidence += result.confidence * weight

            # Aggregate fair_value from strategies that provide it
            fv = _extract_fair_value(signal)
            if fv is not None:
                weighted_fair_value += fv * weight
                fair_value_weight += weight

            contributing_strategies.append(result.strategy_name)
            effective_weights[result.strategy_name] = weight
        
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
        if avg_direction > direction_threshold:
            direction = SignalDirection.LONG
        elif avg_direction < -direction_threshold:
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
            strategy_weights=effective_weights,
            fair_value=(weighted_fair_value / fair_value_weight) if fair_value_weight > 0 else None,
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
        fair_value_sum = 0.0
        fair_value_count = 0
        contributing_strategies = []

        for signal, result in signal_group:
            if signal.direction == SignalDirection.LONG:
                long_count += 1
            elif signal.direction == SignalDirection.SHORT:
                short_count += 1
            total_confidence += result.confidence
            contributing_strategies.append(result.strategy_name)

            fv = _extract_fair_value(signal)
            if fv is not None:
                fair_value_sum += fv
                fair_value_count += 1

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
            fair_value=(fair_value_sum / fair_value_count) if fair_value_count > 0 else None,
        )

    def _max_confidence(
        self,
        market_id: str,
        outcome_id: str,
        signal_group: list[tuple[Signal, StrategyResult]],
        min_confidence: float,
        strategy_weights: Optional[dict[str, float]] = None,
    ) -> Optional[AggregatedSignal]:
        """Max confidence aggregation.

        Takes the signal from the strategy with the highest effective
        confidence.  When ``strategy_weights`` is provided the effective
        confidence is ``raw_confidence * weight``, so affinity-proven
        strategies are preferred.  The min_confidence threshold still
        applies to the *raw* confidence — weights influence ranking,
        not filtering.
        """
        if not signal_group:
            return None

        # Rank by effective confidence = raw confidence * affinity weight
        def _effective_confidence(pair: tuple[Signal, StrategyResult]) -> float:
            _, result = pair
            mult = 1.0
            if strategy_weights:
                mult = strategy_weights.get(result.strategy_name, 1.0)
            return result.confidence * mult

        best_signal, best_result = max(signal_group, key=_effective_confidence)

        # Threshold on RAW confidence (weights influence ranking, not filtering)
        if best_result.confidence < min_confidence:
            return None

        eff_conf = _effective_confidence((best_signal, best_result))

        return AggregatedSignal(
            market_id=market_id,
            outcome_id=outcome_id,
            direction=best_signal.direction,
            strength=best_signal.strength,
            confidence=best_result.confidence,
            contributing_strategies=[best_result.strategy_name],
            strategy_weights={best_result.strategy_name: eff_conf},
            fair_value=_extract_fair_value(best_signal),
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

        # Average fair_value from strategies that provide it
        fair_values = [fv for fv in (_extract_fair_value(s) for s, _ in signal_group) if fv is not None]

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
            fair_value=(sum(fair_values) / len(fair_values)) if fair_values else None,
        )
    
    def _enhance_with_orderbook(
        self,
        aggregated: AggregatedSignal,
        orderbook_signals: "OrderbookSignals",
    ) -> AggregatedSignal:
        """Enhance aggregated signal with orderbook microstructure insights.
        
        Args:
            aggregated: Aggregated signal from strategies.
            orderbook_signals: Orderbook microstructure signals.
        
        Returns:
            Enhanced aggregated signal.
        """
        # Calculate orderbook adjustment
        # Positive signal_strength (buy) should boost LONG signals
        # Negative signal_strength (sell) should boost SHORT signals
        
        orderbook_strength = orderbook_signals.signal_strength
        orderbook_confidence = orderbook_signals.confidence
        
        # Determine if orderbook confirms or contradicts the strategy signal
        strategy_direction_value = 1.0 if aggregated.direction == SignalDirection.LONG else -1.0
        
        # Agreement score: 1.0 if fully aligned, 0.0 if neutral, -1.0 if opposed
        agreement = orderbook_strength * strategy_direction_value
        
        # Blend: use orderbook_weight to determine influence
        confidence_adjustment = agreement * orderbook_confidence * self.orderbook_weight
        
        # Adjust aggregated confidence
        new_confidence = aggregated.confidence * (1.0 + confidence_adjustment)
        new_confidence = max(0.0, min(1.0, new_confidence))
        
        # Potentially flip signal if orderbook strongly disagrees and has high confidence
        flip_threshold = -0.5  # Strong disagreement
        if agreement < flip_threshold and orderbook_confidence > 0.8:
            logger.info(
                "orderbook_signal_flip",
                market_id=aggregated.market_id,
                outcome_id=aggregated.outcome_id,
                original_direction=aggregated.direction.value,
                orderbook_strength=orderbook_strength,
                orderbook_confidence=orderbook_confidence,
            )
            # Don't flip, but reduce confidence significantly
            new_confidence *= 0.5
        
        logger.debug(
            "signal_enhanced_with_orderbook",
            market_id=aggregated.market_id,
            outcome_id=aggregated.outcome_id,
            original_confidence=aggregated.confidence,
            new_confidence=new_confidence,
            orderbook_strength=orderbook_strength,
            agreement=agreement,
        )
        
        # Return enhanced signal (using dataclass replace)
        from dataclasses import replace
        return replace(aggregated, confidence=new_confidence)
