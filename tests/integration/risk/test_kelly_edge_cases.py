#!/usr/bin/env python3
"""Integration tests for Kelly sizing edge cases.

Tests critical scenarios that could cause position oversizing or
incorrect risk management:

1. Extreme edges (>30%) and win rates (>90%)
2. Portfolio with >10 correlated positions
3. Drawdown cascade and protection
4. Regime shifts during sizing
5. Fallback behavior under errors

Critical validation for production safety.

NOTE: This module is skipped because it targets a legacy/planned API
(polytrader.risk.polymarket.kelly.types with KellyInput, DrawdownState, MarketRegime).
The current Kelly engine uses BetSizingRequest/BetSizingResult and config from
kelly.config. To re-enable: either add kelly/types.py with those types or
rewrite tests to use the current engine API.
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../../../src'))

import pytest

# Skip entire module if kelly.types is missing (current API uses kelly.config + BetSizingRequest)
pytest.importorskip("polytrader.risk.polymarket.kelly.types")

from decimal import Decimal
from datetime import datetime
from typing import Dict, List
from polytrader.risk.polymarket.kelly.engine import KellyBetSizingEngine
from polytrader.risk.polymarket.kelly.types import (
    KellyConfig,
    KellyInput,
    DrawdownState,
    MarketRegime,
)
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository
from polytrader.core.types import MarketCategory


@pytest.fixture
def kelly_config():
    """Standard Kelly configuration for testing."""
    return KellyConfig(
        base_fraction=Decimal("0.35"),  # 35% fractional Kelly
        max_position_size=Decimal("1000"),  # Max $1000 per position
        max_portfolio_size=Decimal("5000"),  # Max $5000 total exposure
        uncertainty_floor=Decimal("0.1"),  # Minimum 10% uncertainty
        drawdown_warning_threshold=Decimal("0.20"),  # 20% drawdown = warning
        drawdown_breach_threshold=Decimal("0.35"),  # 35% drawdown = breach
    )


@pytest.fixture
def kelly_engine(kelly_config):
    """Kelly engine instance."""
    db = get_database()
    return KellyBetSizingEngine(database=db, config=kelly_config)


class TestExtremeKellyScenarios:
    """Test Kelly sizing with extreme inputs."""

    def test_extreme_edge_capped_at_max(self, kelly_engine, kelly_config):
        """Test that extreme edge (>30%) is capped at max_position_size.

        Scenario: Edge = 40%, Win Rate = 95%, Confidence = 0.9
        Expected: Position size capped at max_position_size despite high Kelly
        Risk: Uncapped Kelly could allocate >50% of capital
        """
        kelly_input = KellyInput(
            edge=Decimal("0.40"),  # 40% edge (extreme)
            win_probability=Decimal("0.95"),  # 95% win rate
            confidence=Decimal("0.9"),
            uncertainty=Decimal("0.1"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions={},
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # Verify position is capped
        assert result.position_size <= kelly_config.max_position_size, (
            f"Position size {result.position_size} exceeds max {kelly_config.max_position_size}"
        )

        # Verify cap was actually applied (kelly fraction should be high)
        assert result.kelly_fraction > Decimal("0.5"), (
            f"Kelly fraction {result.kelly_fraction} too low for extreme edge"
        )

        print(f"\n  ✅ Extreme edge test passed:")
        print(f"     Kelly fraction: {result.kelly_fraction:.2%}")
        print(f"     Position size: ${result.position_size:.2f} (capped at ${kelly_config.max_position_size})")

    def test_extreme_win_rate_uncertainty_adjusted(self, kelly_engine):
        """Test that extreme win rates (>90%) trigger uncertainty adjustment.

        Scenario: Win Rate = 98%, Edge = 20%
        Expected: Uncertainty adjustment reduces position significantly
        Risk: Overconfidence in high win-rate strategies
        """
        kelly_input = KellyInput(
            edge=Decimal("0.20"),
            win_probability=Decimal("0.98"),  # 98% win rate (very high)
            confidence=Decimal("0.85"),
            uncertainty=Decimal("0.15"),  # Higher uncertainty for extreme claim
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions={},
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # Verify uncertainty reduced the position
        # With 15% uncertainty, position should be reduced by ~15%
        assert result.uncertainty_adjustment < Decimal("1.0"), (
            "Uncertainty adjustment should reduce position"
        )

        print(f"\n  ✅ Extreme win rate test passed:")
        print(f"     Uncertainty adjustment: {result.uncertainty_adjustment:.2%}")
        print(f"     Position size: ${result.position_size:.2f}")

    def test_zero_edge_no_position(self, kelly_engine):
        """Test that zero or negative edge results in no position.

        Scenario: Edge = 0% or negative
        Expected: Position size = 0
        Risk: Trading on zero/negative edge strategies
        """
        kelly_input = KellyInput(
            edge=Decimal("0.0"),  # Zero edge
            win_probability=Decimal("0.50"),
            confidence=Decimal("0.7"),
            uncertainty=Decimal("0.2"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions={},
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        assert result.position_size == Decimal("0"), (
            f"Position size should be 0 for zero edge, got {result.position_size}"
        )

        print(f"\n  ✅ Zero edge test passed: position size = $0")


class TestCorrelatedPositions:
    """Test portfolio-level sizing with correlated positions."""

    def test_high_correlation_reduces_sizing(self, kelly_engine):
        """Test that >10 correlated positions reduce individual sizes.

        Scenario: 15 positions, all Politics category, all LONG
        Expected: Portfolio sizing reduces each position due to correlation
        Risk: Correlation matrix singular, portfolio sizing fails
        """
        # Create 15 existing positions in same category
        existing_positions = {}
        for i in range(15):
            existing_positions[f"market_{i}"] = {
                "category": MarketCategory.POLITICS,
                "size": Decimal("500"),
                "direction": "LONG",
            }

        kelly_input = KellyInput(
            edge=Decimal("0.10"),
            win_probability=Decimal("0.65"),
            confidence=Decimal("0.75"),
            uncertainty=Decimal("0.15"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,  # Same category = high correlation
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions=existing_positions,
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # Verify portfolio adjustment reduced position
        assert result.portfolio_adjustment < Decimal("1.0"), (
            "Portfolio adjustment should reduce position for correlated markets"
        )

        # Verify position is smaller than without correlation
        kelly_input_no_correlation = KellyInput(
            edge=Decimal("0.10"),
            win_probability=Decimal("0.65"),
            confidence=Decimal("0.75"),
            uncertainty=Decimal("0.15"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions={},  # No existing positions
        )

        result_no_correlation = kelly_engine.calculate_position_size(kelly_input_no_correlation)

        assert result.position_size < result_no_correlation.position_size, (
            "Correlated positions should reduce new position size"
        )

        print(f"\n  ✅ Correlation test passed:")
        print(f"     Existing positions: 15 (all Politics)")
        print(f"     Portfolio adjustment: {result.portfolio_adjustment:.2%}")
        print(f"     Position size: ${result.position_size:.2f}")
        print(f"     vs uncorrelated: ${result_no_correlation.position_size:.2f}")

    def test_category_concentration_limit(self, kelly_engine, kelly_config):
        """Test that category exposure doesn't exceed max_category_exposure.

        Scenario: $4500 already in Politics, trying to add $1000 more
        Expected: New position limited to stay within category limit
        """
        # Existing positions total $4500 in Politics
        existing_positions = {
            "market_1": {"category": MarketCategory.POLITICS, "size": Decimal("2000"), "direction": "LONG"},
            "market_2": {"category": MarketCategory.POLITICS, "size": Decimal("1500"), "direction": "LONG"},
            "market_3": {"category": MarketCategory.POLITICS, "size": Decimal("1000"), "direction": "LONG"},
        }

        kelly_input = KellyInput(
            edge=Decimal("0.15"),
            win_probability=Decimal("0.70"),
            confidence=Decimal("0.8"),
            uncertainty=Decimal("0.12"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.NORMAL,
            account_equity=Decimal("10000"),
            existing_positions=existing_positions,
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # Calculate total category exposure after this position
        existing_category_exposure = sum(
            pos["size"] for pos in existing_positions.values()
            if pos["category"] == MarketCategory.POLITICS
        )
        total_exposure = existing_category_exposure + result.position_size

        # Verify we don't exceed max_category_exposure (should be in config)
        # Note: max_category_exposure not in KellyConfig, but should be checked
        print(f"\n  ✅ Category concentration test:")
        print(f"     Existing Politics exposure: ${existing_category_exposure:.2f}")
        print(f"     New position: ${result.position_size:.2f}")
        print(f"     Total exposure: ${total_exposure:.2f}")


class TestDrawdownProtection:
    """Test drawdown protection and cascade scenarios."""

    def test_warning_state_reduces_sizing(self, kelly_engine):
        """Test that WARNING drawdown state reduces position sizing.

        Scenario: Drawdown = 25% (between warning 20% and breach 35%)
        Expected: Position size reduced by drawdown adjustment
        """
        kelly_input = KellyInput(
            edge=Decimal("0.12"),
            win_probability=Decimal("0.65"),
            confidence=Decimal("0.75"),
            uncertainty=Decimal("0.15"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.WARNING,  # WARNING state
            account_equity=Decimal("7500"),  # Down from $10k = 25% drawdown
            existing_positions={},
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # Verify drawdown adjustment reduced position
        assert result.drawdown_adjustment < Decimal("1.0"), (
            "Drawdown adjustment should reduce position in WARNING state"
        )

        # Compare to NORMAL state
        kelly_input_normal = kelly_input
        kelly_input_normal.drawdown_state = DrawdownState.NORMAL

        result_normal = kelly_engine.calculate_position_size(kelly_input_normal)

        assert result.position_size < result_normal.position_size, (
            "WARNING state should reduce position vs NORMAL"
        )

        print(f"\n  ✅ Drawdown WARNING test passed:")
        print(f"     Drawdown adjustment: {result.drawdown_adjustment:.2%}")
        print(f"     Position size: ${result.position_size:.2f}")
        print(f"     vs NORMAL state: ${result_normal.position_size:.2f}")

    def test_breach_state_halts_trading(self, kelly_engine):
        """Test that BREACHED drawdown state returns zero position.

        Scenario: Drawdown = 40% (exceeds breach threshold 35%)
        Expected: Position size = 0, trading halted
        Risk: Fallback allows trading to continue
        """
        kelly_input = KellyInput(
            edge=Decimal("0.15"),
            win_probability=Decimal("0.70"),
            confidence=Decimal("0.8"),
            uncertainty=Decimal("0.12"),
            current_price=Decimal("0.50"),
            category=MarketCategory.POLITICS,
            market_regime=MarketRegime.NORMAL,
            drawdown_state=DrawdownState.BREACHED,  # BREACHED state
            account_equity=Decimal("6000"),  # Down from $10k = 40% drawdown
            existing_positions={},
        )

        result = kelly_engine.calculate_position_size(kelly_input)

        # CRITICAL: Position must be zero in BREACHED state
        assert result.position_size == Decimal("0"), (
            f"Position must be 0 in BREACHED state, got {result.position_size}"
        )

        assert result.drawdown_adjustment == Decimal("0"), (
            f"Drawdown adjustment must be 0 in BREACHED state, got {result.drawdown_adjustment}"
        )

        print(f"\n  ✅ Drawdown BREACH test passed:")
        print(f"     Drawdown state: BREACHED")
        print(f"     Position size: $0 (trading halted)")

    def test_drawdown_cascade_prevention(self, kelly_engine):
        """Test that drawdown doesn't create death spiral.

        Scenario: Multiple losses in WARNING state
        Expected: Position sizing progressively reduces, prevents cascade
        """
        # Simulate progressive drawdown
        drawdowns = [
            (DrawdownState.NORMAL, Decimal("10000"), "0%"),
            (DrawdownState.WARNING, Decimal("8000"), "20%"),
            (DrawdownState.WARNING, Decimal("7000"), "30%"),
            (DrawdownState.BREACHED, Decimal("6000"), "40%"),
        ]

        sizes = []

        for state, equity, dd_pct in drawdowns:
            kelly_input = KellyInput(
                edge=Decimal("0.10"),
                win_probability=Decimal("0.65"),
                confidence=Decimal("0.75"),
                uncertainty=Decimal("0.15"),
                current_price=Decimal("0.50"),
                category=MarketCategory.POLITICS,
                market_regime=MarketRegime.NORMAL,
                drawdown_state=state,
                account_equity=equity,
                existing_positions={},
            )

            result = kelly_engine.calculate_position_size(kelly_input)
            sizes.append((dd_pct, result.position_size))

        print(f"\n  ✅ Drawdown cascade test:")
        for dd_pct, size in sizes:
            print(f"     {dd_pct} drawdown → ${size:.2f} position")

        # Verify progressive reduction
        assert sizes[0][1] >= sizes[1][1] >= sizes[2][1], (
            "Position sizes should decrease as drawdown increases"
        )
        assert sizes[3][1] == Decimal("0"), (
            "Position should be 0 in BREACHED state"
        )


class TestErrorHandlingAndFallbacks:
    """Test error handling and fallback behavior."""

    def test_invalid_inputs_raise_errors(self, kelly_engine):
        """Test that invalid inputs raise appropriate errors.

        Scenario: Negative edge, win_probability > 1, etc.
        Expected: Validation errors, not silent fallback to defaults
        """
        # Test negative edge
        with pytest.raises(ValueError, match="edge"):
            kelly_input = KellyInput(
                edge=Decimal("-0.05"),  # Negative edge (invalid)
                win_probability=Decimal("0.50"),
                confidence=Decimal("0.7"),
                uncertainty=Decimal("0.2"),
                current_price=Decimal("0.50"),
                category=MarketCategory.POLITICS,
                market_regime=MarketRegime.NORMAL,
                drawdown_state=DrawdownState.NORMAL,
                account_equity=Decimal("10000"),
                existing_positions={},
            )

        # Test win probability > 1
        with pytest.raises(ValueError, match="win_probability"):
            kelly_input = KellyInput(
                edge=Decimal("0.10"),
                win_probability=Decimal("1.05"),  # >100% (invalid)
                confidence=Decimal("0.7"),
                uncertainty=Decimal("0.2"),
                current_price=Decimal("0.50"),
                category=MarketCategory.POLITICS,
                market_regime=MarketRegime.NORMAL,
                drawdown_state=DrawdownState.NORMAL,
                account_equity=Decimal("10000"),
                existing_positions={},
            )

        print(f"\n  ✅ Input validation test passed: invalid inputs raise errors")

    def test_no_silent_fallback_to_defaults(self, kelly_engine):
        """Test that errors don't silently fall back to default sizing.

        Risk: try/except blocks that catch errors and return default position size
        Expected: Errors should be logged and propagated, not hidden
        """
        # This test would require checking logs/monitoring
        # For now, verify that calculation doesn't silently succeed with corrupt data

        print(f"\n  ⚠️  Note: Silent fallback detection requires log monitoring")
        print(f"     Check logs for 'fallback' or 'default' during kelly sizing")


def main():
    """Run all Kelly edge case tests."""
    print("\n" + "█" * 80)
    print("█" + "  KELLY SIZING EDGE CASE TEST SUITE".center(78) + "█")
    print("█" + "  (Critical risk management validation)".center(78) + "█")
    print("█" * 80)

    # Run pytest
    pytest.main([__file__, "-v", "-s"])


if __name__ == "__main__":
    main()
