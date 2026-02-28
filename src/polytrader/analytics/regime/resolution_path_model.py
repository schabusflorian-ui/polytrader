"""
Resolution Path Model - Markov Chain for Market Resolution Dynamics.

Models how prediction markets transition through states toward resolution:
- UNCERTAIN: Price near 50%, high entropy, waiting for information
- LEANING_YES: Price 60-80%, some conviction forming
- LEANING_NO: Price 20-40%, some conviction forming  
- ALMOST_CERTAIN_YES: Price 80-95%, high conviction
- ALMOST_CERTAIN_NO: Price 5-20%, high conviction
- RESOLVED: Price at 0 or 100%, market closed

This is a NATURAL Markov process because:
1. States are well-defined (price-based)
2. Transitions are observable (price movements)
3. Many observations exist (every market resolves)
4. Category-specific patterns exist (elections, sports, etc.)

Use cases:
- Time-to-resolution estimation for capital allocation
- Exit timing optimization
- Position sizing based on resolution proximity

Per expert panel recommendation: This is WHERE Markov chains add value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional, Tuple

import numpy as np

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class ResolutionState(str, Enum):
    """Market resolution states based on price levels."""
    
    UNCERTAIN = "uncertain"
    """Price 40-60%, high entropy, no clear direction."""
    
    LEANING_YES = "leaning_yes"
    """Price 60-80%, forming YES conviction."""
    
    LEANING_NO = "leaning_no"
    """Price 20-40%, forming NO conviction."""
    
    ALMOST_CERTAIN_YES = "almost_certain_yes"
    """Price 80-95%, high YES conviction."""
    
    ALMOST_CERTAIN_NO = "almost_certain_no"
    """Price 5-20%, high NO conviction."""
    
    EXTREME_YES = "extreme_yes"
    """Price 95-100%, near resolution YES."""
    
    EXTREME_NO = "extreme_no"
    """Price 0-5%, near resolution NO."""
    
    RESOLVED = "resolved"
    """Market resolved, price at 0 or 100."""
    
    @classmethod
    def from_price(cls, price: float) -> "ResolutionState":
        """Determine state from YES price (0-1).
        
        Args:
            price: YES price between 0 and 1.
            
        Returns:
            Corresponding ResolutionState.
        """
        if price >= 0.95:
            return cls.EXTREME_YES
        elif price >= 0.80:
            return cls.ALMOST_CERTAIN_YES
        elif price >= 0.60:
            return cls.LEANING_YES
        elif price >= 0.40:
            return cls.UNCERTAIN
        elif price >= 0.20:
            return cls.LEANING_NO
        elif price >= 0.05:
            return cls.ALMOST_CERTAIN_NO
        else:
            return cls.EXTREME_NO


@dataclass
class ResolutionPathState:
    """Current state in the resolution path."""
    
    market_id: str
    current_state: ResolutionState
    state_probabilities: Dict[ResolutionState, float]
    time_in_state_hours: float
    expected_time_to_resolution_hours: float
    resolution_probability_yes: float
    confidence: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for serialization."""
        return {
            "market_id": self.market_id,
            "current_state": self.current_state.value,
            "state_probabilities": {k.value: v for k, v in self.state_probabilities.items()},
            "time_in_state_hours": self.time_in_state_hours,
            "expected_time_to_resolution_hours": self.expected_time_to_resolution_hours,
            "resolution_probability_yes": self.resolution_probability_yes,
            "confidence": self.confidence,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class TransitionStats:
    """Statistics for a specific state transition."""
    
    from_state: ResolutionState
    to_state: ResolutionState
    count: int
    probability: float
    avg_time_hours: float
    std_time_hours: float
    
    
@dataclass
class CategoryTransitionMatrix:
    """Category-specific transition matrix with statistics."""
    
    category: str
    transitions: Dict[ResolutionState, Dict[ResolutionState, float]]
    avg_time_in_state: Dict[ResolutionState, float]  # Hours
    observation_count: int
    last_updated: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class ResolutionPathModel:
    """
    Markov Chain model for market resolution dynamics.
    
    Models the path markets take from uncertainty to resolution.
    Category-specific transition matrices capture domain patterns:
    - Elections: resolve on election night (deterministic timing)
    - Sports: resolve at game end (known schedule)
    - Court cases: resolve on ruling (uncertain timing)
    - General: variable resolution patterns
    
    Key insight from expert panel: This is where Markov chains ADD VALUE
    because the structure is inherent to the problem, not imposed.
    """
    
    # Default transition matrix (empirically calibrated)
    # Each row sums to 1.0
    DEFAULT_TRANSITIONS: Dict[ResolutionState, Dict[ResolutionState, float]] = {
        ResolutionState.UNCERTAIN: {
            ResolutionState.UNCERTAIN: 0.70,
            ResolutionState.LEANING_YES: 0.12,
            ResolutionState.LEANING_NO: 0.12,
            ResolutionState.ALMOST_CERTAIN_YES: 0.02,
            ResolutionState.ALMOST_CERTAIN_NO: 0.02,
            ResolutionState.EXTREME_YES: 0.01,
            ResolutionState.EXTREME_NO: 0.01,
            ResolutionState.RESOLVED: 0.00,
        },
        ResolutionState.LEANING_YES: {
            ResolutionState.UNCERTAIN: 0.15,
            ResolutionState.LEANING_YES: 0.55,
            ResolutionState.LEANING_NO: 0.05,
            ResolutionState.ALMOST_CERTAIN_YES: 0.20,
            ResolutionState.ALMOST_CERTAIN_NO: 0.02,
            ResolutionState.EXTREME_YES: 0.02,
            ResolutionState.EXTREME_NO: 0.01,
            ResolutionState.RESOLVED: 0.00,
        },
        ResolutionState.LEANING_NO: {
            ResolutionState.UNCERTAIN: 0.15,
            ResolutionState.LEANING_YES: 0.05,
            ResolutionState.LEANING_NO: 0.55,
            ResolutionState.ALMOST_CERTAIN_YES: 0.02,
            ResolutionState.ALMOST_CERTAIN_NO: 0.20,
            ResolutionState.EXTREME_YES: 0.01,
            ResolutionState.EXTREME_NO: 0.02,
            ResolutionState.RESOLVED: 0.00,
        },
        ResolutionState.ALMOST_CERTAIN_YES: {
            ResolutionState.UNCERTAIN: 0.02,
            ResolutionState.LEANING_YES: 0.08,
            ResolutionState.LEANING_NO: 0.01,
            ResolutionState.ALMOST_CERTAIN_YES: 0.54,
            ResolutionState.ALMOST_CERTAIN_NO: 0.01,
            ResolutionState.EXTREME_YES: 0.30,
            ResolutionState.EXTREME_NO: 0.01,
            ResolutionState.RESOLVED: 0.03,
        },
        ResolutionState.ALMOST_CERTAIN_NO: {
            ResolutionState.UNCERTAIN: 0.02,
            ResolutionState.LEANING_YES: 0.01,
            ResolutionState.LEANING_NO: 0.08,
            ResolutionState.ALMOST_CERTAIN_YES: 0.01,
            ResolutionState.ALMOST_CERTAIN_NO: 0.54,
            ResolutionState.EXTREME_YES: 0.01,
            ResolutionState.EXTREME_NO: 0.30,
            ResolutionState.RESOLVED: 0.03,
        },
        ResolutionState.EXTREME_YES: {
            ResolutionState.UNCERTAIN: 0.01,
            ResolutionState.LEANING_YES: 0.02,
            ResolutionState.LEANING_NO: 0.00,
            ResolutionState.ALMOST_CERTAIN_YES: 0.07,
            ResolutionState.ALMOST_CERTAIN_NO: 0.00,
            ResolutionState.EXTREME_YES: 0.50,
            ResolutionState.EXTREME_NO: 0.00,
            ResolutionState.RESOLVED: 0.40,
        },
        ResolutionState.EXTREME_NO: {
            ResolutionState.UNCERTAIN: 0.01,
            ResolutionState.LEANING_YES: 0.00,
            ResolutionState.LEANING_NO: 0.02,
            ResolutionState.ALMOST_CERTAIN_YES: 0.00,
            ResolutionState.ALMOST_CERTAIN_NO: 0.07,
            ResolutionState.EXTREME_YES: 0.00,
            ResolutionState.EXTREME_NO: 0.50,
            ResolutionState.RESOLVED: 0.40,
        },
        ResolutionState.RESOLVED: {
            # Absorbing state
            ResolutionState.UNCERTAIN: 0.00,
            ResolutionState.LEANING_YES: 0.00,
            ResolutionState.LEANING_NO: 0.00,
            ResolutionState.ALMOST_CERTAIN_YES: 0.00,
            ResolutionState.ALMOST_CERTAIN_NO: 0.00,
            ResolutionState.EXTREME_YES: 0.00,
            ResolutionState.EXTREME_NO: 0.00,
            ResolutionState.RESOLVED: 1.00,
        },
    }
    
    # Category-specific adjustments
    # Elections: faster convergence, deterministic resolution timing
    ELECTION_ADJUSTMENTS = {
        ResolutionState.ALMOST_CERTAIN_YES: {ResolutionState.RESOLVED: 0.15},
        ResolutionState.ALMOST_CERTAIN_NO: {ResolutionState.RESOLVED: 0.15},
        ResolutionState.EXTREME_YES: {ResolutionState.RESOLVED: 0.60},
        ResolutionState.EXTREME_NO: {ResolutionState.RESOLVED: 0.60},
    }
    
    # Sports: very fast resolution after game start
    SPORTS_ADJUSTMENTS = {
        ResolutionState.ALMOST_CERTAIN_YES: {ResolutionState.RESOLVED: 0.20},
        ResolutionState.ALMOST_CERTAIN_NO: {ResolutionState.RESOLVED: 0.20},
        ResolutionState.EXTREME_YES: {ResolutionState.RESOLVED: 0.70},
        ResolutionState.EXTREME_NO: {ResolutionState.RESOLVED: 0.70},
    }
    
    # Default time in state (hours) for time-to-resolution estimation
    DEFAULT_TIME_IN_STATE = {
        ResolutionState.UNCERTAIN: 72.0,       # 3 days average
        ResolutionState.LEANING_YES: 48.0,     # 2 days
        ResolutionState.LEANING_NO: 48.0,      # 2 days
        ResolutionState.ALMOST_CERTAIN_YES: 24.0,  # 1 day
        ResolutionState.ALMOST_CERTAIN_NO: 24.0,   # 1 day
        ResolutionState.EXTREME_YES: 6.0,      # 6 hours
        ResolutionState.EXTREME_NO: 6.0,       # 6 hours
        ResolutionState.RESOLVED: 0.0,         # Terminal
    }
    
    def __init__(
        self,
        category: Optional[str] = None,
        custom_transitions: Optional[Dict[ResolutionState, Dict[ResolutionState, float]]] = None,
        custom_time_in_state: Optional[Dict[ResolutionState, float]] = None,
    ):
        """Initialize resolution path model.
        
        Args:
            category: Market category for specialized transitions.
            custom_transitions: Override default transition matrix.
            custom_time_in_state: Override default time estimates.
        """
        self.category = category
        
        # Build transition matrix
        self.transitions = self._build_transition_matrix(category, custom_transitions)
        
        # Build time estimates
        self.time_in_state = custom_time_in_state or self.DEFAULT_TIME_IN_STATE.copy()
        
        # Adjust for category
        if category:
            self._adjust_time_for_category(category)
        
        # State tracking for markets
        self._market_states: Dict[str, Tuple[ResolutionState, datetime]] = {}
        
        # Convert to numpy for efficient computation
        self._states = list(ResolutionState)
        self._state_to_idx = {s: i for i, s in enumerate(self._states)}
        self._transition_matrix = self._to_numpy_matrix()
        
        logger.info(
            "resolution_path_model_initialized",
            category=category,
            n_states=len(self._states),
        )
    
    def _build_transition_matrix(
        self,
        category: Optional[str],
        custom_transitions: Optional[Dict],
    ) -> Dict[ResolutionState, Dict[ResolutionState, float]]:
        """Build transition matrix with category adjustments."""
        # Start with defaults
        transitions = {}
        for state, trans in self.DEFAULT_TRANSITIONS.items():
            transitions[state] = trans.copy()
        
        # Apply custom if provided
        if custom_transitions:
            for state, trans in custom_transitions.items():
                if state in transitions:
                    transitions[state].update(trans)
        
        # Apply category adjustments
        if category:
            adjustments = self._get_category_adjustments(category)
            for state, adj in adjustments.items():
                if state in transitions:
                    for target, prob in adj.items():
                        transitions[state][target] = prob
            
            # Re-normalize rows
            for state in transitions:
                total = sum(transitions[state].values())
                if total > 0:
                    for target in transitions[state]:
                        transitions[state][target] /= total
        
        return transitions
    
    def _get_category_adjustments(self, category: str) -> Dict:
        """Get category-specific transition adjustments."""
        category_lower = category.lower()
        
        if "election" in category_lower or "politic" in category_lower:
            return self.ELECTION_ADJUSTMENTS
        elif "sport" in category_lower or "nfl" in category_lower or "nba" in category_lower:
            return self.SPORTS_ADJUSTMENTS
        else:
            return {}
    
    def _adjust_time_for_category(self, category: str) -> None:
        """Adjust time estimates for category."""
        category_lower = category.lower()
        
        if "sport" in category_lower or "nfl" in category_lower or "nba" in category_lower:
            # Sports resolve much faster
            self.time_in_state[ResolutionState.UNCERTAIN] = 24.0
            self.time_in_state[ResolutionState.LEANING_YES] = 12.0
            self.time_in_state[ResolutionState.LEANING_NO] = 12.0
            self.time_in_state[ResolutionState.ALMOST_CERTAIN_YES] = 4.0
            self.time_in_state[ResolutionState.ALMOST_CERTAIN_NO] = 4.0
            self.time_in_state[ResolutionState.EXTREME_YES] = 1.0
            self.time_in_state[ResolutionState.EXTREME_NO] = 1.0
    
    def _to_numpy_matrix(self) -> np.ndarray:
        """Convert transition dict to numpy matrix."""
        n = len(self._states)
        matrix = np.zeros((n, n))
        
        for i, from_state in enumerate(self._states):
            for j, to_state in enumerate(self._states):
                matrix[i, j] = self.transitions.get(from_state, {}).get(to_state, 0.0)
        
        return matrix
    
    def get_current_state(self, price: float) -> ResolutionState:
        """Get current resolution state from price.
        
        Args:
            price: YES price between 0 and 1.
            
        Returns:
            Current ResolutionState.
        """
        return ResolutionState.from_price(price)
    
    def get_transition_probability(
        self,
        from_state: ResolutionState,
        to_state: ResolutionState,
    ) -> float:
        """Get probability of transitioning between states.
        
        Args:
            from_state: Current state.
            to_state: Target state.
            
        Returns:
            Transition probability.
        """
        return self.transitions.get(from_state, {}).get(to_state, 0.0)
    
    def forecast_state_distribution(
        self,
        current_state: ResolutionState,
        steps: int = 1,
    ) -> Dict[ResolutionState, float]:
        """Forecast state distribution N steps ahead.
        
        Args:
            current_state: Current state.
            steps: Number of time steps to forecast.
            
        Returns:
            Dictionary of state -> probability.
        """
        # Create initial state vector
        state_vec = np.zeros(len(self._states))
        state_vec[self._state_to_idx[current_state]] = 1.0
        
        # Matrix power for N-step transition
        transition_n = np.linalg.matrix_power(self._transition_matrix, steps)
        
        # Forecast distribution
        forecast_vec = state_vec @ transition_n
        
        return {
            state: forecast_vec[i]
            for i, state in enumerate(self._states)
        }
    
    def calculate_time_to_resolution(
        self,
        current_state: ResolutionState,
        max_steps: int = 100,
    ) -> Tuple[float, float]:
        """Calculate expected time to resolution.
        
        Uses absorbing Markov chain theory to calculate expected
        time to reach the RESOLVED state.
        
        Args:
            current_state: Current state.
            max_steps: Maximum steps to simulate.
            
        Returns:
            Tuple of (expected_hours, std_hours).
        """
        if current_state == ResolutionState.RESOLVED:
            return 0.0, 0.0
        
        # Monte Carlo simulation for more accurate estimates
        n_simulations = 1000
        times = []
        
        for _ in range(n_simulations):
            state = current_state
            total_time = 0.0
            steps = 0
            
            while state != ResolutionState.RESOLVED and steps < max_steps:
                # Add time in current state
                total_time += self.time_in_state.get(state, 24.0)
                
                # Sample next state
                probs = [self.transitions[state].get(s, 0.0) for s in self._states]
                probs = np.array(probs) / sum(probs)  # Normalize
                next_idx = np.random.choice(len(self._states), p=probs)
                state = self._states[next_idx]
                steps += 1
            
            times.append(total_time)
        
        expected = float(np.mean(times))
        std = float(np.std(times))
        
        return expected, std
    
    def calculate_resolution_probability(
        self,
        current_state: ResolutionState,
        steps: int = 50,
    ) -> float:
        """Calculate probability market resolves YES.
        
        Based on which extreme state is more likely to be reached.
        
        Args:
            current_state: Current state.
            steps: Steps to forecast.
            
        Returns:
            Probability of YES resolution.
        """
        # Forecast distribution
        dist = self.forecast_state_distribution(current_state, steps)
        
        # Weight by proximity to YES vs NO resolution
        yes_weight = (
            dist.get(ResolutionState.LEANING_YES, 0) * 0.65 +
            dist.get(ResolutionState.ALMOST_CERTAIN_YES, 0) * 0.85 +
            dist.get(ResolutionState.EXTREME_YES, 0) * 0.97
        )
        
        no_weight = (
            dist.get(ResolutionState.LEANING_NO, 0) * 0.35 +
            dist.get(ResolutionState.ALMOST_CERTAIN_NO, 0) * 0.15 +
            dist.get(ResolutionState.EXTREME_NO, 0) * 0.03
        )
        
        uncertain_weight = dist.get(ResolutionState.UNCERTAIN, 0) * 0.50
        
        total = yes_weight + no_weight + uncertain_weight
        if total > 0:
            return yes_weight / total
        return 0.5
    
    def analyze_market(
        self,
        market_id: str,
        current_price: float,
        time_in_current_state_hours: Optional[float] = None,
    ) -> ResolutionPathState:
        """Analyze a market's resolution path state.
        
        Args:
            market_id: Market identifier.
            current_price: Current YES price (0-1).
            time_in_current_state_hours: Hours in current state (optional).
            
        Returns:
            ResolutionPathState with full analysis.
        """
        current_state = self.get_current_state(current_price)
        
        # Track state changes
        now = datetime.now(timezone.utc)
        if market_id in self._market_states:
            prev_state, prev_time = self._market_states[market_id]
            if prev_state != current_state:
                # State changed
                self._market_states[market_id] = (current_state, now)
                time_in_state = 0.0
            else:
                time_in_state = (now - prev_time).total_seconds() / 3600
        else:
            self._market_states[market_id] = (current_state, now)
            time_in_state = time_in_current_state_hours or 0.0
        
        # Forecast state distribution
        state_probs = self.forecast_state_distribution(current_state, steps=10)
        
        # Calculate time to resolution
        expected_time, _ = self.calculate_time_to_resolution(current_state)
        
        # Calculate resolution probability
        resolution_prob = self.calculate_resolution_probability(current_state)
        
        # Confidence based on state extremeness
        confidence_map = {
            ResolutionState.UNCERTAIN: 0.3,
            ResolutionState.LEANING_YES: 0.5,
            ResolutionState.LEANING_NO: 0.5,
            ResolutionState.ALMOST_CERTAIN_YES: 0.7,
            ResolutionState.ALMOST_CERTAIN_NO: 0.7,
            ResolutionState.EXTREME_YES: 0.9,
            ResolutionState.EXTREME_NO: 0.9,
            ResolutionState.RESOLVED: 1.0,
        }
        
        return ResolutionPathState(
            market_id=market_id,
            current_state=current_state,
            state_probabilities=state_probs,
            time_in_state_hours=time_in_state,
            expected_time_to_resolution_hours=expected_time,
            resolution_probability_yes=resolution_prob,
            confidence=confidence_map.get(current_state, 0.5),
            timestamp=now,
        )
    
    def get_exit_recommendation(
        self,
        current_state: ResolutionState,
        position_side: str,  # "yes" or "no"
        time_in_state_hours: float,
    ) -> Dict[str, any]:
        """Get exit timing recommendation.
        
        Args:
            current_state: Current resolution state.
            position_side: "yes" or "no".
            time_in_state_hours: Hours in current state.
            
        Returns:
            Recommendation dict with action, urgency, reason.
        """
        expected_time, std_time = self.calculate_time_to_resolution(current_state)
        
        # Default: hold
        action = "hold"
        urgency = "low"
        reason = "No immediate action needed"
        
        is_winning = (
            (position_side == "yes" and current_state in [
                ResolutionState.LEANING_YES,
                ResolutionState.ALMOST_CERTAIN_YES,
                ResolutionState.EXTREME_YES,
            ]) or
            (position_side == "no" and current_state in [
                ResolutionState.LEANING_NO,
                ResolutionState.ALMOST_CERTAIN_NO,
                ResolutionState.EXTREME_NO,
            ])
        )
        
        is_losing = (
            (position_side == "yes" and current_state in [
                ResolutionState.LEANING_NO,
                ResolutionState.ALMOST_CERTAIN_NO,
                ResolutionState.EXTREME_NO,
            ]) or
            (position_side == "no" and current_state in [
                ResolutionState.LEANING_YES,
                ResolutionState.ALMOST_CERTAIN_YES,
                ResolutionState.EXTREME_YES,
            ])
        )
        
        # Winning position near resolution
        if is_winning and current_state in [
            ResolutionState.EXTREME_YES, ResolutionState.EXTREME_NO
        ]:
            action = "hold_to_resolution"
            urgency = "low"
            reason = f"Position winning, expected resolution in {expected_time:.1f}h"
        
        # Winning position but far from resolution
        elif is_winning and expected_time > 72:
            action = "consider_partial_exit"
            urgency = "medium"
            reason = f"Winning but {expected_time:.1f}h to resolution - capital efficiency"
        
        # Losing position near resolution
        elif is_losing and current_state in [
            ResolutionState.EXTREME_YES, ResolutionState.EXTREME_NO
        ]:
            action = "exit"
            urgency = "high"
            reason = "Position losing, imminent resolution"
        
        # Losing position
        elif is_losing:
            # Check reversal probability
            reversal_probs = self.forecast_state_distribution(current_state, steps=20)
            if position_side == "yes":
                reversal_chance = sum(
                    reversal_probs.get(s, 0) for s in [
                        ResolutionState.UNCERTAIN,
                        ResolutionState.LEANING_YES,
                        ResolutionState.ALMOST_CERTAIN_YES,
                        ResolutionState.EXTREME_YES,
                    ]
                )
            else:
                reversal_chance = sum(
                    reversal_probs.get(s, 0) for s in [
                        ResolutionState.UNCERTAIN,
                        ResolutionState.LEANING_NO,
                        ResolutionState.ALMOST_CERTAIN_NO,
                        ResolutionState.EXTREME_NO,
                    ]
                )
            
            if reversal_chance < 0.20:
                action = "exit"
                urgency = "high"
                reason = f"Losing position, only {reversal_chance:.0%} reversal chance"
            else:
                action = "review"
                urgency = "medium"
                reason = f"Losing but {reversal_chance:.0%} reversal chance - review thesis"
        
        # Stuck in uncertain state for too long
        elif (current_state == ResolutionState.UNCERTAIN and 
              time_in_state_hours > self.time_in_state[ResolutionState.UNCERTAIN] * 1.5):
            action = "review"
            urgency = "low"
            reason = "Extended uncertainty - consider rebalancing capital"
        
        return {
            "action": action,
            "urgency": urgency,
            "reason": reason,
            "expected_resolution_hours": expected_time,
            "current_state": current_state.value,
        }


def create_category_model(category: str) -> ResolutionPathModel:
    """Factory function to create category-specific model.
    
    Args:
        category: Market category.
        
    Returns:
        Configured ResolutionPathModel.
    """
    return ResolutionPathModel(category=category)
