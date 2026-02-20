"""
Signal Fusion Engine for unified signals system.

Combines multiple signal sources into unified signals with intelligent weighting,
conflict resolution, and human-readable explanations.
"""

from __future__ import annotations

import asyncio
import math
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import uuid4

from polytrader.core.logging import get_logger
from polytrader.orchestration.events import EventBus, EventType
from polytrader.signals.polymarket.signal_collector import SignalCollector
from polytrader.signals.polymarket.signal_registry import SignalRegistry
from polytrader.signals.polymarket.unified_signals import UnifiedSignal
from polytrader.data.storage import Database

# Type checking imports
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from polytrader.signals.polymarket.regime_detector import RegimeDetector

logger = get_logger(__name__)

# Trusted single sources that can generate signals without requiring consensus
# These are market microstructure signals that have strong directional value on their own
# Note: insider_risk removed - it conflicts with fresh_wallet_activity (follow vs avoid)
# Strategies can still access insider_risk data via IntelligenceAnalyzer directly
TRUSTED_SINGLE_SOURCES = {"whale_net_flow", "orderbook_imbalance"}


class SignalFusionEngine:
    """Combines multiple signal sources into unified signals.
    
    DESIGN PRINCIPLES:
    - Uses existing analyzers (OrderbookAnalyzer, FactorCalculator, IntelligenceAnalyzer)
    - Does NOT replace existing signal flow
    - Conservative: requires 2+ sources agreeing
    - Transparent: explains reasoning
    - Monitorable: emits events to EventBus
    - Performance: async DB writes, 750ms target latency
    """
    
    def __init__(
        self,
        registry: SignalRegistry,
        collector: SignalCollector,
        database: Optional[Database] = None,
        regime_detector: Optional["RegimeDetector"] = None,
        event_bus: Optional[EventBus] = None,
        min_sources: int = 2,
        staleness_threshold_seconds: int = 300,
    ):
        """Initialize fusion engine.
        
        Args:
            registry: Signal source registry.
            collector: Signal collector.
            database: Optional database for persisting signals.
            regime_detector: Optional regime detector for adaptive weighting.
            event_bus: Optional event bus for monitoring.
            min_sources: Minimum sources required (default: 2).
            staleness_threshold_seconds: Staleness threshold (default: 300s).
        """
        self.registry = registry
        self.collector = collector
        self.database = database
        self.regime_detector = regime_detector
        self.event_bus = event_bus
        self.min_sources = min_sources
        self.staleness_threshold = staleness_threshold_seconds
        self.logger = get_logger(__name__)
    
    async def generate_unified_signal(
        self,
        market_id: str,
        outcome_id: str,
        timeout_ms: int = 750,
    ) -> Optional[UnifiedSignal]:
        """Generate unified signal from multiple sources.
        
        Steps:
        1. Collect available signals (with circuit breakers)
        2. Check staleness
        3. Apply regime-aware weighting
        4. Check for signal agreement (min 2 sources)
        5. Calculate composite score and confidence
        6. Generate explanation
        7. Determine position sizing
        8. Return UnifiedSignal
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeout_ms: Timeout in milliseconds (default: 750ms).
            
        Returns:
            UnifiedSignal or None if insufficient data/agreement.
        """
        start_time = time.time()
        
        try:
            # Collect signals with timeout
            signals = await asyncio.wait_for(
                self.collector.collect_signals(market_id, outcome_id),
                timeout=timeout_ms / 1000
            )
            
            # Check minimum sources (allow single source for trusted market microstructure signals)
            if len(signals) < self.min_sources:
                # Check if single source is a trusted source (whale, insider, orderbook)
                if len(signals) == 1:
                    source_name = list(signals.keys())[0]
                    if source_name in TRUSTED_SINGLE_SOURCES:
                        self.logger.info(
                            "single_trusted_source_allowed",
                            market_id=market_id,
                            source=source_name,
                            reason="Trusted market microstructure signal",
                        )
                        # Continue processing - don't return None
                    else:
                        self.logger.warning(
                            "insufficient_signal_sources",
                            market_id=market_id,
                            sources=len(signals),
                            source_names=list(signals.keys()),
                            required=self.min_sources,
                            trusted_sources=list(TRUSTED_SINGLE_SOURCES),
                        )
                        return None
                else:
                    self.logger.warning(
                        "insufficient_signal_sources",
                        market_id=market_id,
                        sources=len(signals),
                        required=self.min_sources,
                    )
                    return None
            
            # Check staleness
            max_age = max(
                s.get("age_seconds", 0.0) for s in signals.values()
            )
            is_stale = max_age > self.staleness_threshold
            
            # Detect regime (use existing detector)
            regime = None
            if self.regime_detector:
                try:
                    regime = await asyncio.wait_for(
                        self.regime_detector.detect_regime(market_id),
                        timeout=0.1  # 100ms max for regime detection
                    )
                except asyncio.TimeoutError:
                    self.logger.debug("regime_detection_timeout", market_id=market_id)
            
            # Apply regime-aware weights (disabled for first 30 days)
            weights = self.registry.get_regime_weights(regime)
            
            # Fuse signals
            fused = self._fuse_signals(signals, weights)
            
            # Check agreement
            agreement_score = fused["agreement_score"]
            if agreement_score < 0.5:
                self.logger.debug(
                    "low_signal_agreement",
                    market_id=market_id,
                    agreement=agreement_score,
                )
                # Reduce confidence for low agreement
                fused["confidence"] *= 0.8
            
            # Generate explanation
            explanation = self._generate_explanation(signals, fused, weights)
            
            # Create UnifiedSignal
            signal = UnifiedSignal.create(
                market_id=market_id,
                outcome_id=outcome_id,
                direction=fused["direction"],
                strength=fused["strength"],
                confidence=fused["confidence"],
                contributing_signals=fused["contributing_signals"],
                signal_weights=fused["weights_used"],
                signal_age=max_age,
                is_stale=is_stale,
                expected_edge=fused["expected_edge"],
                risk_score=fused["risk_score"],
                time_horizon=fused["time_horizon"],
                primary_reason=explanation["primary"],
                supporting_reasons=explanation["supporting"],
                contrary_signals=explanation["contrary"],
                signal_quality=fused["quality"],
                recommended_position_size=fused["position_size"],
                ttl_minutes=5,
            )
            
            # Async database write (don't block)
            if self.database:
                asyncio.create_task(self._persist_signal(signal))
            
            # Emit event
            if self.event_bus:
                try:
                    await self.event_bus.publish(
                        EventType.SIGNAL_GENERATED,
                        data={
                            "signal_id": signal.signal_id,
                            "market_id": market_id,
                            "quality": signal.signal_quality,
                            "confidence": signal.confidence,
                        },
                        source="unified_signals"
                    )
                except Exception as e:
                    self.logger.warning("event_publish_failed", error=str(e))
            
            latency_ms = (time.time() - start_time) * 1000
            self.logger.info(
                "unified_signal_generated",
                market_id=market_id[:16],
                quality=signal.signal_quality,
                latency_ms=round(latency_ms, 1),
                sources_used=len(signals),
                agreement=round(agreement_score, 2),
            )
            
            return signal
            
        except asyncio.TimeoutError:
            self.logger.error(
                "signal_generation_timeout",
                market_id=market_id,
                timeout_ms=timeout_ms,
            )
            return None
        except Exception as e:
            self.logger.error(
                "signal_generation_failed",
                market_id=market_id,
                error=str(e),
            )
            return None
    
    def _fuse_signals(
        self,
        signals: Dict[str, Any],
        weights: Dict[str, float],
    ) -> Dict[str, Any]:
        """Fuse multiple signals with weighted average.

        Args:
            signals: Dictionary of source_id → signal data.
            weights: Dictionary of source_id → weight.

        Returns:
            Fused signal data.
        """
        # Time decay configuration: 5% decay per day
        # At 1 day: decay = 0.95, at 7 days: decay = 0.70, at 14 days: decay = 0.49
        DECAY_RATE_PER_DAY = 0.05

        # Extract scores and weights
        total_weight = 0.0
        weighted_score = 0.0
        weighted_confidence = 0.0
        contributing_signals = {}
        weights_used = {}

        for source_id, signal_data in signals.items():
            weight = weights.get(source_id, 0.0)
            if weight <= 0:
                continue

            score = signal_data.get("score", 0.0)
            confidence = signal_data.get("confidence", 0.5)

            # Apply time decay based on signal age
            age_seconds = signal_data.get("age_seconds", 0.0)
            if age_seconds > 0:
                age_days = age_seconds / 86400.0
                decay_factor = math.exp(-DECAY_RATE_PER_DAY * age_days)
            else:
                decay_factor = 1.0

            # Apply decay to effective weight
            effective_weight = weight * decay_factor

            total_weight += effective_weight
            weighted_score += score * effective_weight
            weighted_confidence += confidence * effective_weight

            contributing_signals[source_id] = score
            weights_used[source_id] = weight  # Store original weight for audit
        
        if total_weight == 0:
            # No valid signals
            return self._empty_fused_signal()
        
        # Normalize
        avg_score = weighted_score / total_weight
        avg_confidence = weighted_confidence / total_weight
        
        # Determine direction and strength
        if avg_score > 0.1:
            direction = "BUY"
            strength = min(1.0, abs(avg_score))
        elif avg_score < -0.1:
            direction = "SELL"
            strength = min(1.0, abs(avg_score))
        else:
            direction = "NEUTRAL"
            strength = abs(avg_score)
        
        # Calculate agreement score
        agreement_score = self._calculate_agreement(signals, direction)
        
        # Determine signal quality
        if avg_confidence > 0.7 and agreement_score > 0.7:
            quality = "high"
        elif avg_confidence > 0.5 and agreement_score > 0.5:
            quality = "medium"
        else:
            quality = "low"
        
        # Estimate edge (simplified - could be more sophisticated)
        expected_edge = abs(avg_score) * 0.1  # Max 10% edge
        
        # Estimate risk (inverse of confidence)
        risk_score = 1.0 - avg_confidence
        
        # Time horizon based on signal composition
        time_horizon = self._determine_time_horizon(signals)
        
        # Position size (conservative)
        position_size = min(0.05, avg_confidence * abs(avg_score) * 0.1)
        
        return {
            "direction": direction,
            "strength": strength,
            "confidence": avg_confidence,
            "contributing_signals": contributing_signals,
            "weights_used": weights_used,
            "agreement_score": agreement_score,
            "expected_edge": expected_edge,
            "risk_score": risk_score,
            "time_horizon": time_horizon,
            "quality": quality,
            "position_size": position_size,
        }
    
    def _calculate_agreement(
        self,
        signals: Dict[str, Any],
        direction: str,
    ) -> float:
        """Calculate how well signals agree on direction.

        Args:
            signals: Dictionary of signals.
            direction: Final direction.

        Returns:
            Agreement score [0.0, 1.0].
        """
        if not signals:
            return 0.0

        # Single source has no agreement to measure - return 0.0
        # This triggers the existing confidence penalty (0.8x) in generate_unified_signal
        if len(signals) == 1:
            return 0.0

        agreeing = 0
        total = 0
        
        for signal_data in signals.values():
            score = signal_data.get("score", 0.0)
            total += 1
            
            if direction == "BUY" and score > 0:
                agreeing += 1
            elif direction == "SELL" and score < 0:
                agreeing += 1
            elif direction == "NEUTRAL" and abs(score) < 0.1:
                agreeing += 1
        
        return agreeing / total if total > 0 else 0.0
    
    def _determine_time_horizon(
        self,
        signals: Dict[str, Any],
    ) -> str:
        """Determine time horizon based on signal composition.
        
        Args:
            signals: Dictionary of signals.
            
        Returns:
            Time horizon: 'immediate', 'short_term', or 'medium_term'.
        """
        # Orderbook = immediate, momentum = short_term, whale = medium_term
        if "orderbook_imbalance" in signals:
            return "immediate"
        elif "price_momentum" in signals or "strategy_signals" in signals:
            return "short_term"
        else:
            return "medium_term"
    
    def _generate_explanation(
        self,
        signals: Dict[str, Any],
        fused: Dict[str, Any],
        weights: Dict[str, float],
    ) -> Dict[str, Any]:
        """Generate human-readable explanation.
        
        Args:
            signals: Raw signals.
            fused: Fused signal data.
            weights: Weights used.
            
        Returns:
            Dictionary with primary, supporting, and contrary reasons.
        """
        # Find strongest contributing signal
        strongest_source = None
        strongest_score = 0.0
        
        for source_id, score in fused["contributing_signals"].items():
            if abs(score) > abs(strongest_score):
                strongest_score = score
                strongest_source = source_id
        
        # Generate primary reason
        primary = self._format_reason(strongest_source, signals.get(strongest_source))
        
        # Find supporting signals (same direction)
        supporting = []
        contrary = []
        
        direction = fused["direction"]
        
        for source_id, score in fused["contributing_signals"].items():
            if source_id == strongest_source:
                continue
            
            signal_data = signals.get(source_id)
            reason = self._format_reason(source_id, signal_data)
            
            # Check if supporting or contrary
            if direction == "BUY" and score > 0:
                supporting.append(reason)
            elif direction == "SELL" and score < 0:
                supporting.append(reason)
            elif direction == "NEUTRAL" and abs(score) < 0.1:
                supporting.append(reason)
            else:
                contrary.append(reason)
        
        return {
            "primary": primary,
            "supporting": supporting[:3],  # Limit to top 3
            "contrary": contrary[:2],  # Limit to top 2
        }
    
    def _format_reason(
        self,
        source_id: Optional[str],
        signal_data: Optional[Dict[str, Any]],
    ) -> str:
        """Format a signal source into human-readable reason.
        
        Args:
            source_id: Source identifier.
            signal_data: Signal data.
            
        Returns:
            Formatted reason string.
        """
        if not source_id or not signal_data:
            return "Unknown signal"
        
        source_meta = self.registry.get_source(source_id)
        source_name = source_meta.name if source_meta else source_id
        
        score = signal_data.get("score", 0.0)
        direction_text = "positive" if score > 0 else "negative" if score < 0 else "neutral"
        
        return f"{source_name} showing {direction_text} signal (strength: {abs(score):.2f})"
    
    def _empty_fused_signal(self) -> Dict[str, Any]:
        """Return empty fused signal data.
        
        Returns:
            Empty signal dictionary.
        """
        return {
            "direction": "NEUTRAL",
            "strength": 0.0,
            "confidence": 0.0,
            "contributing_signals": {},
            "weights_used": {},
            "agreement_score": 0.0,
            "expected_edge": 0.0,
            "risk_score": 1.0,
            "time_horizon": "short_term",
            "quality": "low",
            "position_size": 0.0,
        }
    
    async def _persist_signal(self, signal: UnifiedSignal) -> None:
        """Persist signal to database (async, non-blocking).
        
        Args:
            signal: UnifiedSignal to persist.
        """
        try:
            from polytrader.data.storage.models import UnifiedSignalModel

            # Calculate audit trail fields
            num_sources = len(signal.contributing_signals) if signal.contributing_signals else 0
            primary_source = None
            is_single_trusted = False

            if signal.contributing_signals:
                # Find the source with the highest contribution score
                primary_source = max(
                    signal.contributing_signals,
                    key=lambda k: abs(signal.contributing_signals.get(k, 0))
                )
                # Check if this is a single trusted source signal
                if num_sources == 1:
                    single_source = list(signal.contributing_signals.keys())[0]
                    is_single_trusted = single_source in TRUSTED_SINGLE_SOURCES

            async with self.database.async_session() as session:
                model = UnifiedSignalModel(
                    signal_id=signal.signal_id,
                    market_id=signal.market_id,
                    outcome_id=signal.outcome_id,
                    created_at=signal.timestamp,
                    direction=signal.direction,
                    strength=signal.strength,
                    confidence=signal.confidence,
                    contributing_signals=signal.contributing_signals,
                    signal_weights=signal.signal_weights,
                    signal_age=signal.signal_age,
                    is_stale=signal.is_stale,
                    expected_edge=signal.expected_edge,
                    risk_score=signal.risk_score,
                    time_horizon=signal.time_horizon,
                    primary_reason=signal.primary_reason,
                    supporting_reasons=signal.supporting_reasons,
                    contrary_signals=signal.contrary_signals,
                    signal_quality=signal.signal_quality,
                    recommended_position_size=signal.recommended_position_size,
                    expires_at=signal.expires_at,
                    # Audit trail columns
                    num_contributing_sources=num_sources,
                    is_single_trusted_source=is_single_trusted,
                    primary_source=primary_source,
                )
                
                session.add(model)
                await session.commit()
                
                self.logger.debug(
                    "signal_persisted",
                    signal_id=signal.signal_id,
                    market_id=signal.market_id[:16],
                )
        except Exception as e:
            self.logger.error(
                "signal_persistence_failed",
                signal_id=signal.signal_id,
                error=str(e),
            )
