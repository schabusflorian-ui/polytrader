"""
Signal scorer and ranker for unified signals.

Scores and ranks unified signals by expected value and portfolio constraints.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.unified_signals import UnifiedSignal

logger = get_logger(__name__)


class SignalScorer:
    """Score and rank unified signals.
    
    DESIGN PRINCIPLES:
    - Conservative scoring (don't oversell signal quality)
    - Portfolio-aware (considers existing positions)
    - Transparent (clear scoring logic)
    """
    
    def __init__(self):
        """Initialize signal scorer."""
        self.logger = get_logger(__name__)
    
    def score_signal(self, signal: UnifiedSignal) -> float:
        """Calculate overall signal score (0-100).
        
        Scoring factors:
        - Base: strength × confidence
        - Staleness penalty
        - Edge boost
        - Risk penalty
        - Quality bonus
        
        Args:
            signal: UnifiedSignal to score.
            
        Returns:
            Score from 0-100.
        """
        # Base score: strength × confidence
        base_score = signal.strength * signal.confidence * 100
        
        # Staleness penalty
        if signal.is_stale:
            base_score *= 0.7
        
        # Edge boost (10%+ edge gets 20% boost)
        if signal.expected_edge > 0.10:
            base_score *= 1.2
        elif signal.expected_edge > 0.05:
            base_score *= 1.1
        
        # Risk penalty
        if signal.risk_score > 0.7:
            base_score *= 0.8
        elif signal.risk_score > 0.5:
            base_score *= 0.9
        
        # Quality bonus
        if signal.signal_quality == "high":
            base_score *= 1.1
        elif signal.signal_quality == "low":
            base_score *= 0.9
        
        # Agreement bonus
        agreement = signal.get_agreement_score()
        if agreement > 0.8:
            base_score *= 1.05
        
        return min(100.0, max(0.0, base_score))
    
    async def rank_signals(
        self,
        signals: List[UnifiedSignal],
        portfolio_state: Optional[Dict[str, Any]] = None,
    ) -> List[UnifiedSignal]:
        """Rank signals considering portfolio constraints.
        
        Ranking factors:
        - Signal score (primary)
        - Portfolio diversification
        - Correlation constraints
        - Available capital
        
        Args:
            signals: List of UnifiedSignals.
            portfolio_state: Optional portfolio state.
            
        Returns:
            Ranked list of signals.
        """
        if not signals:
            return []
        
        # Score each signal
        scored = [(self.score_signal(s), s) for s in signals]
        
        # Sort by score (highest first)
        scored.sort(key=lambda x: x[0], reverse=True)
        
        # Apply portfolio constraints if provided
        if portfolio_state:
            scored = self._apply_portfolio_constraints(scored, portfolio_state)
        
        self.logger.debug(
            "signals_ranked",
            total_signals=len(signals),
            top_score=scored[0][0] if scored else 0,
        )
        
        return [s for _, s in scored]
    
    def _apply_portfolio_constraints(
        self,
        scored_signals: List[tuple[float, UnifiedSignal]],
        portfolio_state: Dict[str, Any],
    ) -> List[tuple[float, UnifiedSignal]]:
        """Apply portfolio constraints to ranking.
        
        Args:
            scored_signals: List of (score, signal) tuples.
            portfolio_state: Portfolio state.
            
        Returns:
            Adjusted list of (score, signal) tuples.
        """
        # Extract existing positions
        existing_markets = set(portfolio_state.get("positions", {}).keys())
        
        # Penalize signals for markets we're already in
        adjusted = []
        for score, signal in scored_signals:
            if signal.market_id in existing_markets:
                # Reduce score by 20% for existing positions
                score *= 0.8
            adjusted.append((score, signal))
        
        # Re-sort after adjustment
        adjusted.sort(key=lambda x: x[0], reverse=True)
        
        return adjusted
    
    def filter_actionable(
        self,
        signals: List[UnifiedSignal],
        min_score: float = 50.0,
    ) -> List[UnifiedSignal]:
        """Filter signals to only actionable ones above minimum score.
        
        Args:
            signals: List of UnifiedSignals.
            min_score: Minimum score threshold (default: 50.0).
            
        Returns:
            Filtered list of actionable signals.
        """
        actionable = []
        
        for signal in signals:
            if not signal.is_actionable():
                continue
            
            score = self.score_signal(signal)
            if score >= min_score:
                actionable.append(signal)
        
        self.logger.debug(
            "signals_filtered",
            total=len(signals),
            actionable=len(actionable),
            min_score=min_score,
        )
        
        return actionable
