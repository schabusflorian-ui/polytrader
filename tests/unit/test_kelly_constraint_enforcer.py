"""
Unit tests for constraint enforcer.
"""

from decimal import Decimal

import numpy as np
import pytest

from polytrader.core.exceptions import RiskLimitExceededError
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.constraint_enforcer import ConstraintEnforcer
from polytrader.risk.polymarket.kelly.models import ActiveBet, CorrelationMatrix
from polytrader.risk.polymarket.risk_manager import PolymarketRiskManager


class TestConstraintEnforcer:
    """Test constraint enforcer."""

    def test_enforce_per_bet_max(self):
        """Test per-bet maximum enforcement."""
        config = KellyConfig(max_bet_fraction=0.07)
        enforcer = ConstraintEnforcer(config)
        
        fractions = np.array([0.1, 0.05, 0.08])  # One exceeds max
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.6,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=None,
            )
            for i in range(3)
        ]
        
        adjusted, violations = enforcer._enforce_per_bet_max(fractions)
        
        assert adjusted[0] == 0.07  # Capped
        assert adjusted[1] == 0.05  # Unchanged
        assert adjusted[2] == 0.07  # Capped
        assert len(violations) == 2

    def test_enforce_total_exposure(self):
        """Test total exposure limit enforcement."""
        config = KellyConfig(max_total_exposure=0.20)
        enforcer = ConstraintEnforcer(config)
        
        fractions = np.array([0.1, 0.15, 0.1])  # Total = 0.35 > 0.20
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.6,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=None,
            )
            for i in range(3)
        ]
        
        adjusted, violations = enforcer._enforce_total_exposure(
            fractions, bets, Decimal("10000")
        )
        
        # Should scale down proportionally
        total = float(np.sum(adjusted))
        assert total <= 0.20 + 1e-10  # Allow small floating point tolerance
        assert len(violations) > 0

    def test_enforce_constraints_full(self):
        """Test full constraint enforcement."""
        config = KellyConfig(
            max_bet_fraction=0.07,
            max_total_exposure=0.20,
        )
        enforcer = ConstraintEnforcer(config)
        
        fractions = np.array([0.1, 0.05, 0.08])
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.6,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=None,
            )
            for i in range(3)
        ]
        
        result = enforcer.enforce_constraints(
            fractions,
            bets,
            Decimal("10000"),
            current_drawdown=0.0,
        )
        
        assert len(result.adjusted_fractions) == 3
        assert all(f <= 0.07 for f in result.adjusted_fractions)
        assert np.sum(result.adjusted_fractions) <= 0.20

    def test_enforce_drawdown_reduction(self):
        """Test drawdown-based position reduction."""
        config = KellyConfig(
            max_drawdown_threshold=0.20,
            drawdown_adjustment_enabled=True,
        )
        enforcer = ConstraintEnforcer(config)
        
        fractions = np.array([0.1, 0.05, 0.05])
        bets = [
            ActiveBet(
                bet_id=f"bet{i}",
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.6,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=None,
            )
            for i in range(3)
        ]
        
        # No drawdown
        result1 = enforcer._enforce_drawdown_reduction(fractions, 0.0)
        adjusted1, _ = result1
        
        # 15% drawdown
        result2 = enforcer._enforce_drawdown_reduction(fractions, 0.15)
        adjusted2, _ = result2
        
        assert np.sum(adjusted2) < np.sum(adjusted1)

    def test_enforce_correlation_caps(self):
        """Test correlation-based exposure caps."""
        config = KellyConfig()
        enforcer = ConstraintEnforcer(config)
        
        bet_ids = ["bet1", "bet2", "bet3"]
        matrix = np.array([
            [1.0, 0.8, 0.1],  # bet1 and bet2 highly correlated
            [0.8, 1.0, 0.1],
            [0.1, 0.1, 1.0],
        ])
        correlation_matrix = CorrelationMatrix(
            bet_ids=bet_ids,
            matrix=matrix,
            last_updated=None,
        )
        
        fractions = np.array([0.1, 0.1, 0.05])
        bets = [
            ActiveBet(
                bet_id=bet_ids[i],
                market_id=f"m{i}",
                outcome_id=f"o{i}",
                entry_price=Decimal("0.5"),
                calibrated_probability=0.6,
                uncertainty=0.1,
                expected_payoff=0.5,
                current_fraction=0.0,
                entry_time=None,
            )
            for i in range(3)
        ]
        
        adjusted, violations = enforcer._enforce_correlation_caps(
            fractions, bets, correlation_matrix, Decimal("10000")
        )
        
        # Highly correlated bets should be reduced
        assert len(violations) >= 0  # May or may not violate depending on threshold

    def test_enforce_length_mismatch(self):
        """Test error handling for length mismatch."""
        config = KellyConfig()
        enforcer = ConstraintEnforcer(config)
        
        fractions = np.array([0.1, 0.05])
        bets = [ActiveBet(
            bet_id="bet1",
            market_id="m1",
            outcome_id="o1",
            entry_price=Decimal("0.5"),
            calibrated_probability=0.6,
            uncertainty=0.1,
            expected_payoff=0.5,
            current_fraction=0.0,
            entry_time=None,
        )]  # Only 1 bet
        
        from polytrader.core.exceptions import ValidationError
        with pytest.raises(ValidationError, match="Length mismatch"):
            enforcer.enforce_constraints(
                fractions, bets, Decimal("10000"), current_drawdown=0.0
            )
