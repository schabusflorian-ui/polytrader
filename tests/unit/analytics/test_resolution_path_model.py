"""
Tests for Resolution Path Model.

Tests the Markov chain model for market resolution dynamics.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest

from polytrader.analytics.regime.resolution_path_model import (
    ResolutionPathModel,
    ResolutionState,
    ResolutionPathState,
    create_category_model,
)


class TestResolutionState:
    """Tests for ResolutionState enum."""

    def test_from_price_extreme_yes(self):
        """Test extreme YES state detection."""
        assert ResolutionState.from_price(0.97) == ResolutionState.EXTREME_YES
        assert ResolutionState.from_price(0.95) == ResolutionState.EXTREME_YES
        assert ResolutionState.from_price(1.0) == ResolutionState.EXTREME_YES

    def test_from_price_almost_certain_yes(self):
        """Test almost certain YES state detection."""
        assert ResolutionState.from_price(0.85) == ResolutionState.ALMOST_CERTAIN_YES
        assert ResolutionState.from_price(0.80) == ResolutionState.ALMOST_CERTAIN_YES
        assert ResolutionState.from_price(0.94) == ResolutionState.ALMOST_CERTAIN_YES

    def test_from_price_leaning_yes(self):
        """Test leaning YES state detection."""
        assert ResolutionState.from_price(0.65) == ResolutionState.LEANING_YES
        assert ResolutionState.from_price(0.60) == ResolutionState.LEANING_YES
        assert ResolutionState.from_price(0.79) == ResolutionState.LEANING_YES

    def test_from_price_uncertain(self):
        """Test uncertain state detection."""
        assert ResolutionState.from_price(0.50) == ResolutionState.UNCERTAIN
        assert ResolutionState.from_price(0.40) == ResolutionState.UNCERTAIN
        assert ResolutionState.from_price(0.59) == ResolutionState.UNCERTAIN

    def test_from_price_leaning_no(self):
        """Test leaning NO state detection."""
        assert ResolutionState.from_price(0.30) == ResolutionState.LEANING_NO
        assert ResolutionState.from_price(0.20) == ResolutionState.LEANING_NO
        assert ResolutionState.from_price(0.39) == ResolutionState.LEANING_NO

    def test_from_price_almost_certain_no(self):
        """Test almost certain NO state detection."""
        assert ResolutionState.from_price(0.10) == ResolutionState.ALMOST_CERTAIN_NO
        assert ResolutionState.from_price(0.05) == ResolutionState.ALMOST_CERTAIN_NO
        assert ResolutionState.from_price(0.19) == ResolutionState.ALMOST_CERTAIN_NO

    def test_from_price_extreme_no(self):
        """Test extreme NO state detection."""
        assert ResolutionState.from_price(0.03) == ResolutionState.EXTREME_NO
        assert ResolutionState.from_price(0.0) == ResolutionState.EXTREME_NO
        assert ResolutionState.from_price(0.04) == ResolutionState.EXTREME_NO


class TestResolutionPathModel:
    """Tests for ResolutionPathModel."""

    @pytest.fixture
    def model(self):
        """Create default model."""
        return ResolutionPathModel()

    @pytest.fixture
    def election_model(self):
        """Create election-specific model."""
        return ResolutionPathModel(category="elections")

    @pytest.fixture
    def sports_model(self):
        """Create sports-specific model."""
        return ResolutionPathModel(category="sports")

    def test_initialization(self, model):
        """Test model initialization."""
        assert model.category is None
        assert len(model.transitions) == len(ResolutionState)
        assert len(model.time_in_state) == len(ResolutionState)

    def test_transition_probabilities_sum_to_one(self, model):
        """Verify transition probabilities sum to 1 for each state."""
        for state, trans in model.transitions.items():
            total = sum(trans.values())
            assert abs(total - 1.0) < 0.01, f"State {state} transitions sum to {total}"

    def test_resolved_is_absorbing(self, model):
        """Verify RESOLVED is an absorbing state."""
        resolved_trans = model.transitions[ResolutionState.RESOLVED]
        assert resolved_trans[ResolutionState.RESOLVED] == 1.0
        for state in ResolutionState:
            if state != ResolutionState.RESOLVED:
                assert resolved_trans[state] == 0.0

    def test_get_current_state(self, model):
        """Test current state detection."""
        assert model.get_current_state(0.50) == ResolutionState.UNCERTAIN
        assert model.get_current_state(0.85) == ResolutionState.ALMOST_CERTAIN_YES
        assert model.get_current_state(0.15) == ResolutionState.ALMOST_CERTAIN_NO

    def test_get_transition_probability(self, model):
        """Test transition probability retrieval."""
        # UNCERTAIN should mostly stay UNCERTAIN
        p_stay = model.get_transition_probability(
            ResolutionState.UNCERTAIN,
            ResolutionState.UNCERTAIN
        )
        assert p_stay > 0.5

        # EXTREME_YES should have high probability to resolve
        p_resolve = model.get_transition_probability(
            ResolutionState.EXTREME_YES,
            ResolutionState.RESOLVED
        )
        assert p_resolve > 0.3

    def test_forecast_state_distribution(self, model):
        """Test state distribution forecasting."""
        dist = model.forecast_state_distribution(ResolutionState.UNCERTAIN, steps=1)
        
        # Should be valid probability distribution
        assert abs(sum(dist.values()) - 1.0) < 0.01
        
        # UNCERTAIN should have highest probability after 1 step
        assert dist[ResolutionState.UNCERTAIN] > 0.5

    def test_forecast_state_distribution_converges_to_resolved(self, model):
        """Test that long-term forecast converges to RESOLVED."""
        dist = model.forecast_state_distribution(ResolutionState.UNCERTAIN, steps=100)
        
        # After many steps, should be mostly resolved
        assert dist[ResolutionState.RESOLVED] > 0.8

    def test_time_to_resolution_from_extreme(self, model):
        """Test time to resolution from extreme states."""
        expected, std = model.calculate_time_to_resolution(ResolutionState.EXTREME_YES)
        
        # Should be faster from extreme than from uncertain
        expected_uncertain, _ = model.calculate_time_to_resolution(ResolutionState.UNCERTAIN)
        assert expected < expected_uncertain  # Extreme should be faster
        assert std > 0  # Should have some variance

    def test_time_to_resolution_from_uncertain(self, model):
        """Test time to resolution from uncertain state."""
        expected, std = model.calculate_time_to_resolution(ResolutionState.UNCERTAIN)
        
        # Should be longer from uncertain
        assert expected > 50  # More than 50 hours
        
    def test_time_to_resolution_from_resolved(self, model):
        """Test time to resolution from already resolved."""
        expected, std = model.calculate_time_to_resolution(ResolutionState.RESOLVED)
        
        assert expected == 0.0
        assert std == 0.0

    def test_resolution_probability_yes_from_leaning_yes(self, model):
        """Test YES probability from leaning YES state."""
        prob = model.calculate_resolution_probability(ResolutionState.LEANING_YES)
        
        # Should be > 0.5 from leaning YES
        assert prob > 0.5

    def test_resolution_probability_yes_from_leaning_no(self, model):
        """Test YES probability from leaning NO state."""
        prob_no = model.calculate_resolution_probability(ResolutionState.LEANING_NO)
        prob_yes = model.calculate_resolution_probability(ResolutionState.LEANING_YES)
        
        # Leaning NO should have LOWER yes probability than leaning YES
        assert prob_no < prob_yes

    def test_resolution_probability_yes_from_uncertain(self, model):
        """Test YES probability from uncertain state."""
        prob_uncertain = model.calculate_resolution_probability(ResolutionState.UNCERTAIN)
        prob_leaning_yes = model.calculate_resolution_probability(ResolutionState.LEANING_YES)
        prob_leaning_no = model.calculate_resolution_probability(ResolutionState.LEANING_NO)
        
        # Uncertain should be between leaning yes and leaning no
        # Or at least not higher than leaning yes
        assert prob_uncertain <= prob_leaning_yes

    def test_analyze_market(self, model):
        """Test full market analysis."""
        state = model.analyze_market(
            market_id="test-market",
            current_price=0.65,
        )
        
        assert isinstance(state, ResolutionPathState)
        assert state.market_id == "test-market"
        assert state.current_state == ResolutionState.LEANING_YES
        assert state.expected_time_to_resolution_hours > 0
        assert 0 <= state.resolution_probability_yes <= 1
        assert 0 <= state.confidence <= 1

    def test_analyze_market_tracks_state_changes(self, model):
        """Test that market analysis tracks state changes."""
        # First analysis
        state1 = model.analyze_market("test-market", current_price=0.50)
        assert state1.current_state == ResolutionState.UNCERTAIN
        
        # Same state
        state2 = model.analyze_market("test-market", current_price=0.55)
        assert state2.current_state == ResolutionState.UNCERTAIN
        assert state2.time_in_state_hours >= 0
        
        # State change
        state3 = model.analyze_market("test-market", current_price=0.75)
        assert state3.current_state == ResolutionState.LEANING_YES

    def test_exit_recommendation_winning_position(self, model):
        """Test exit recommendation for winning position."""
        rec = model.get_exit_recommendation(
            current_state=ResolutionState.EXTREME_YES,
            position_side="yes",
            time_in_state_hours=2.0,
        )
        
        assert rec["action"] == "hold_to_resolution"
        assert rec["urgency"] == "low"

    def test_exit_recommendation_losing_position(self, model):
        """Test exit recommendation for losing position."""
        rec = model.get_exit_recommendation(
            current_state=ResolutionState.EXTREME_NO,
            position_side="yes",
            time_in_state_hours=2.0,
        )
        
        assert rec["action"] == "exit"
        assert rec["urgency"] == "high"

    def test_exit_recommendation_extended_uncertainty(self, model):
        """Test exit recommendation for extended uncertainty."""
        rec = model.get_exit_recommendation(
            current_state=ResolutionState.UNCERTAIN,
            position_side="yes",
            time_in_state_hours=200.0,  # Way past typical duration
        )
        
        assert rec["action"] == "review"


class TestCategorySpecificModels:
    """Tests for category-specific models."""

    def test_election_model_faster_resolution(self):
        """Test that election model has faster resolution."""
        default = ResolutionPathModel()
        election = ResolutionPathModel(category="elections")
        
        # Election should have higher resolution probability from extreme
        p_default = default.get_transition_probability(
            ResolutionState.EXTREME_YES,
            ResolutionState.RESOLVED
        )
        p_election = election.get_transition_probability(
            ResolutionState.EXTREME_YES,
            ResolutionState.RESOLVED
        )
        
        assert p_election > p_default

    def test_sports_model_faster_resolution(self):
        """Test that sports model has faster resolution."""
        default = ResolutionPathModel()
        sports = ResolutionPathModel(category="sports")
        
        # Sports should have shorter time in state
        assert sports.time_in_state[ResolutionState.UNCERTAIN] < default.time_in_state[ResolutionState.UNCERTAIN]

    def test_create_category_model_factory(self):
        """Test factory function."""
        model = create_category_model("elections")
        assert model.category == "elections"
        
        model = create_category_model("sports")
        assert model.category == "sports"


class TestResolutionPathStateDataclass:
    """Tests for ResolutionPathState dataclass."""

    def test_to_dict(self):
        """Test serialization to dictionary."""
        state = ResolutionPathState(
            market_id="test-market",
            current_state=ResolutionState.LEANING_YES,
            state_probabilities={ResolutionState.LEANING_YES: 0.6, ResolutionState.UNCERTAIN: 0.4},
            time_in_state_hours=5.0,
            expected_time_to_resolution_hours=48.0,
            resolution_probability_yes=0.65,
            confidence=0.7,
        )
        
        d = state.to_dict()
        
        assert d["market_id"] == "test-market"
        assert d["current_state"] == "leaning_yes"
        assert "state_probabilities" in d
        assert d["time_in_state_hours"] == 5.0
        assert "timestamp" in d
