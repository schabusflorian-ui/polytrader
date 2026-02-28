"""
Unified Signal model and related types for multi-source signal fusion.

This module provides the UnifiedSignal model which combines signals from
multiple sources (whale activity, insider risk, orderbook, intelligence, strategies)
into a single, richly annotated signal with composition tracking and human-readable explanations.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from uuid import uuid4

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.signal_aggregator import AggregatedSignal

logger = get_logger(__name__)


@dataclass
class UnifiedSignal:
    """Unified signal combining multiple signal sources.
    
    This is a richer signal format compared to the basic Signal model,
    including:
    - Composition tracking (which sources contributed)
    - Staleness tracking (age of contributing signals)
    - Human-readable explanations
    - Risk assessment
    - Recommended position sizing
    
    Designed to work alongside existing signal infrastructure via the
    SignalAdapter compatibility layer.
    """
    
    signal_id: str
    """Unique identifier for this signal."""
    
    market_id: str
    """Market ID this signal applies to."""
    
    outcome_id: str
    """Outcome ID within the market."""
    
    timestamp: datetime
    """When this signal was generated."""
    
    # Core signal
    direction: str
    """Signal direction: 'BUY', 'SELL', or 'NEUTRAL'."""
    
    strength: float
    """Signal strength [0.0, 1.0], where 1.0 is strongest."""
    
    confidence: float
    """Confidence in this signal [0.0, 1.0], based on source agreement."""
    
    # Signal composition
    contributing_signals: Dict[str, float]
    """Map of source_id → signal score for each contributing source."""
    
    signal_weights: Dict[str, float]
    """Map of source_id → weight used in fusion for each contributing source."""
    
    # Staleness tracking (from critical review)
    signal_age: float
    """Age in seconds of the oldest contributing signal."""
    
    is_stale: bool
    """True if any contributing signal is older than staleness threshold."""
    
    # Context
    expected_edge: float
    """Expected profit as percentage (e.g., 0.10 = 10% edge)."""
    
    risk_score: float
    """Risk score [0.0, 1.0], where 1.0 is highest risk."""
    
    time_horizon: str
    """Time horizon: 'immediate', 'short_term', or 'medium_term'."""
    
    # Explanation
    primary_reason: str
    """Human-readable primary reason for this signal."""
    
    supporting_reasons: List[str] = field(default_factory=list)
    """List of supporting reasons (aligned signals)."""
    
    contrary_signals: List[str] = field(default_factory=list)
    """List of contrary signals (disagreeing indicators)."""
    
    # Metadata
    signal_quality: str = "medium"
    """Signal quality: 'high', 'medium', or 'low'."""
    
    recommended_position_size: float = 0.0
    """Recommended position size as fraction of portfolio."""
    
    expires_at: Optional[datetime] = None
    """When this signal expires and should no longer be used."""
    
    def to_aggregated_signal(self) -> AggregatedSignal:
        """Convert to AggregatedSignal for existing pipeline compatibility.
        
        Uses the SignalAdapter to convert this UnifiedSignal to an
        AggregatedSignal that can be processed by the existing signal pipeline.
        
        Returns:
            AggregatedSignal compatible with existing systems.
        """
        from polytrader.signals.polymarket.signal_adapter import SignalAdapter
        return SignalAdapter.unified_to_aggregated(self)
    
    def is_expired(self) -> bool:
        """Check if this signal has expired.
        
        Returns:
            True if signal has expired.
        """
        if self.expires_at is None:
            return False
        return datetime.now(timezone.utc) >= self.expires_at
    
    def is_actionable(self) -> bool:
        """Check if this signal is actionable.
        
        A signal is actionable if:
        - Direction is not NEUTRAL
        - Confidence is above minimum threshold (0.5)
        - Signal has not expired
        - Signal is not stale (or stale signals are accepted)
        
        Returns:
            True if signal should be acted upon.
        """
        if self.direction == "NEUTRAL":
            return False
        
        if self.confidence < 0.5:
            return False
        
        if self.is_expired():
            return False
        
        # Note: We don't filter on staleness here - that's a quality indicator
        # but stale signals can still be actionable if confidence is high enough
        
        return True
    
    def get_agreement_score(self) -> float:
        """Calculate how well the contributing signals agree.

        Returns:
            Agreement score [0.0, 1.0], where 1.0 means all sources agree.
            Returns 0.0 for single-source signals (no agreement to measure).
        """
        if not self.contributing_signals:
            return 0.0

        # Single source has no agreement to measure
        if len(self.contributing_signals) == 1:
            return 0.0

        # Count signals pointing in the same direction as the final signal
        same_direction = 0
        opposite_direction = 0
        
        for source_id, score in self.contributing_signals.items():
            if self.direction == "BUY" and score > 0:
                same_direction += 1
            elif self.direction == "SELL" and score < 0:
                same_direction += 1
            elif self.direction == "NEUTRAL" and abs(score) < 0.1:
                same_direction += 1
            else:
                opposite_direction += 1
        
        total = same_direction + opposite_direction
        if total == 0:
            return 0.0
        
        return same_direction / total
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization.
        
        Returns:
            Dictionary representation of this signal.
        """
        return {
            "signal_id": self.signal_id,
            "market_id": self.market_id,
            "outcome_id": self.outcome_id,
            "timestamp": self.timestamp.isoformat(),
            "direction": self.direction,
            "strength": self.strength,
            "confidence": self.confidence,
            "contributing_signals": self.contributing_signals,
            "signal_weights": self.signal_weights,
            "signal_age": self.signal_age,
            "is_stale": self.is_stale,
            "expected_edge": self.expected_edge,
            "risk_score": self.risk_score,
            "time_horizon": self.time_horizon,
            "primary_reason": self.primary_reason,
            "supporting_reasons": self.supporting_reasons,
            "contrary_signals": self.contrary_signals,
            "signal_quality": self.signal_quality,
            "recommended_position_size": self.recommended_position_size,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "agreement_score": self.get_agreement_score(),
            "is_actionable": self.is_actionable(),
        }
    
    @classmethod
    def create(
        cls,
        market_id: str,
        outcome_id: str,
        direction: str,
        strength: float,
        confidence: float,
        contributing_signals: Dict[str, float],
        signal_weights: Dict[str, float],
        primary_reason: str,
        supporting_reasons: Optional[List[str]] = None,
        contrary_signals: Optional[List[str]] = None,
        signal_age: float = 0.0,
        is_stale: bool = False,
        expected_edge: float = 0.0,
        risk_score: float = 0.5,
        time_horizon: str = "short_term",
        signal_quality: str = "medium",
        recommended_position_size: float = 0.0,
        ttl_minutes: int = 5,
    ) -> "UnifiedSignal":
        """Create a new UnifiedSignal with sensible defaults.
        
        Args:
            market_id: Market ID.
            outcome_id: Outcome ID.
            direction: Signal direction ('BUY', 'SELL', 'NEUTRAL').
            strength: Signal strength [0.0, 1.0].
            confidence: Confidence [0.0, 1.0].
            contributing_signals: Map of source_id → score.
            signal_weights: Map of source_id → weight.
            primary_reason: Main reason for signal.
            supporting_reasons: Supporting reasons.
            contrary_signals: Contrary indicators.
            signal_age: Age of oldest signal in seconds.
            is_stale: Whether signal is stale.
            expected_edge: Expected edge as decimal.
            risk_score: Risk score [0.0, 1.0].
            time_horizon: Time horizon.
            signal_quality: Quality rating.
            recommended_position_size: Recommended size as fraction.
            ttl_minutes: Time to live in minutes.
            
        Returns:
            New UnifiedSignal instance.
        """
        return cls(
            signal_id=str(uuid4()),
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=datetime.now(timezone.utc),
            direction=direction,
            strength=strength,
            confidence=confidence,
            contributing_signals=contributing_signals,
            signal_weights=signal_weights,
            signal_age=signal_age,
            is_stale=is_stale,
            expected_edge=expected_edge,
            risk_score=risk_score,
            time_horizon=time_horizon,
            primary_reason=primary_reason,
            supporting_reasons=supporting_reasons or [],
            contrary_signals=contrary_signals or [],
            signal_quality=signal_quality,
            recommended_position_size=recommended_position_size,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
        )


@dataclass
class SignalSourceMetrics:
    """Performance metrics for a signal source.
    
    Used by SignalValidator to track historical performance
    of each signal source for adaptive weighting.
    """
    
    source_id: str
    """Signal source identifier."""
    
    ic_score: float = 0.0
    """Information Coefficient (correlation with outcomes)."""
    
    win_rate: float = 0.0
    """Win rate [0.0, 1.0]."""
    
    sharpe_ratio: float = 0.0
    """Sharpe ratio of returns."""
    
    sample_size: int = 0
    """Number of samples used to calculate metrics."""
    
    is_validated: bool = False
    """True if sufficient samples exist for validation."""
    
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    """When these metrics were last calculated."""
