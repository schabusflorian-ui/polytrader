"""
Integration tests for agent attribution end-to-end flow.

Tests the complete flow: Strategy → Signal → Agent Attribution → Order
"""

from unittest.mock import Mock, patch

import pytest

from polytrader.agents.strategy_agent_map import get_agent_for_strategy
from polytrader.signals.polymarket.strategies.strategy_result import StrategyResult
from polytrader.core.models import Signal, SignalDirection


class TestAgentAttributionFlow:
    """Test end-to-end agent attribution flow."""

    def test_signal_engine_adds_agent_attribution(self):
        """Test that SignalEngine._add_agent_attribution() works correctly."""
        from polytrader.signals.polymarket.signal_engine import SignalEngine

        # Create a signal engine instance
        engine = SignalEngine(persist_results=False)

        # Create a mock strategy result with signals
        signal1 = Signal(
            market_id="market_123",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="orderflow_strategy",
        )

        signal2 = Signal(
            market_id="market_123",
            outcome_id="outcome_no",
            direction=SignalDirection.SHORT,
            strength=0.6,
            source="orderflow_strategy",
        )

        from datetime import datetime, timezone

        result = StrategyResult(
            strategy_name="orderflow_strategy",
            signals=[signal1, signal2],
            confidence=0.75,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        # Call _add_agent_attribution
        engine._add_agent_attribution(result)

        # Verify both signals have agent_name
        # Note: Signals may be replaced with model_copy if frozen, so check result.signals
        assert result.signals[0].metadata is not None
        assert result.signals[0].metadata["agent_name"] == "agent_06"  # orderflow → agent_06
        assert result.signals[0].metadata["strategy_name"] == "orderflow_strategy"

        assert result.signals[1].metadata is not None
        assert result.signals[1].metadata["agent_name"] == "agent_06"
        assert result.signals[1].metadata["strategy_name"] == "orderflow_strategy"

    def test_signal_engine_handles_empty_signals(self):
        """Test that _add_agent_attribution handles empty signals gracefully."""
        from polytrader.signals.polymarket.signal_engine import SignalEngine

        engine = SignalEngine(persist_results=False)

        # Result with no signals
        from datetime import datetime

        result = StrategyResult(
            strategy_name="orderflow_strategy",
            signals=[],
            confidence=0.0,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        # Should not raise error
        engine._add_agent_attribution(result)

    def test_signal_engine_handles_unknown_strategy(self):
        """Test that unknown strategies get 'unknown' agent."""
        from polytrader.signals.polymarket.signal_engine import SignalEngine

        engine = SignalEngine(persist_results=False)

        signal = Signal(
            market_id="market_123",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="unknown_strategy",
        )

        from datetime import datetime

        result = StrategyResult(
            strategy_name="unknown_strategy_xyz",
            signals=[signal],
            confidence=0.5,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        engine._add_agent_attribution(result)

        # Check result.signals (may be replaced with model_copy if frozen)
        assert result.signals[0].metadata["agent_name"] == "unknown"
        assert result.signals[0].metadata["strategy_name"] == "unknown_strategy_xyz"

    def test_order_metadata_extraction(self):
        """Test that _order_metadata_from_strategy_result extracts agent_name."""
        from polytrader.signals.polymarket.signal_to_order import (
            _order_metadata_from_strategy_result,
        )

        # Create signal with agent_name in metadata
        signal = Signal(
            market_id="market_123",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="value_based_market_selection",
            metadata={
                "agent_name": "agent_01",
                "strategy_name": "value_based_market_selection",
            },
        )

        from datetime import datetime

        result = StrategyResult(
            strategy_name="value_based_market_selection",
            signals=[signal],
            confidence=0.9,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        # Extract metadata
        order_metadata = _order_metadata_from_strategy_result(result)

        # Verify agent_name extracted
        assert "agent_name" in order_metadata
        assert order_metadata["agent_name"] == "agent_01"
        assert order_metadata["strategy_name"] == "value_based_market_selection"

    def test_order_metadata_handles_missing_agent_name(self):
        """Test that missing agent_name doesn't break order creation."""
        from polytrader.signals.polymarket.signal_to_order import (
            _order_metadata_from_strategy_result,
        )

        # Signal without agent_name
        signal = Signal(
            market_id="market_123",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.8,
            source="some_strategy",
        )

        from datetime import datetime

        result = StrategyResult(
            strategy_name="some_strategy",
            signals=[signal],
            confidence=0.5,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        # Should not crash
        order_metadata = _order_metadata_from_strategy_result(result)

        # agent_name should not be in metadata (or can be None)
        # This is acceptable - old signals without attribution
        assert order_metadata is not None

    def test_full_attribution_flow(self):
        """Test complete flow: Strategy name → Agent name → Order metadata."""
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        from polytrader.signals.polymarket.signal_to_order import (
            _order_metadata_from_strategy_result,
        )

        # Step 1: Create strategy result
        signal = Signal(
            market_id="market_123",
            outcome_id="outcome_yes",
            direction=SignalDirection.LONG,
            strength=0.85,
            source="orderflow_strategy",
        )

        from datetime import datetime

        result = StrategyResult(
            strategy_name="orderflow_strategy",
            signals=[signal],
            confidence=0.80,
            market_conditions={},
            metadata={},
            timestamp=datetime.now(timezone.utc),
        )

        # Step 2: SignalEngine adds agent attribution
        engine = SignalEngine(persist_results=False)
        engine._add_agent_attribution(result)

        # Step 3: Verify signal has agent_name (check result.signals, not original signal)
        assert result.signals[0].metadata["agent_name"] == "agent_06"

        # Step 4: Extract to order metadata
        order_metadata = _order_metadata_from_strategy_result(result)

        # Step 5: Verify order metadata has agent_name
        assert order_metadata["agent_name"] == "agent_06"
        assert order_metadata["strategy_name"] == "orderflow_strategy"

        print("✓ Full attribution flow validated: orderflow_strategy → agent_06 → order")


class TestAllStrategiesMapped:
    """Test that all strategies in AGENT_BUNDLES are mapped."""

    def test_all_strategies_have_agent_mapping(self):
        """Verify every strategy in AGENT_BUNDLES has a reverse mapping."""
        from polytrader.agents.strategy_agent_map import (
            AGENT_BUNDLES,
            STRATEGY_TO_AGENT_MAP,
        )

        # Collect all strategies from AGENT_BUNDLES
        all_strategies = set()
        for agent_name, (specialization, strategies) in AGENT_BUNDLES.items():
            all_strategies.update(strategies)

        # Verify each strategy has a mapping
        for strategy in all_strategies:
            assert (
                strategy in STRATEGY_TO_AGENT_MAP
            ), f"Strategy '{strategy}' not in STRATEGY_TO_AGENT_MAP"

        print(f"✓ All {len(all_strategies)} strategies have agent mappings")

    def test_no_duplicate_strategies(self):
        """Verify no strategy belongs to multiple agents."""
        from polytrader.agents.strategy_agent_map import AGENT_BUNDLES

        strategy_counts = {}

        for agent_name, (specialization, strategies) in AGENT_BUNDLES.items():
            for strategy in strategies:
                if strategy not in strategy_counts:
                    strategy_counts[strategy] = []
                strategy_counts[strategy].append(agent_name)

        # Find duplicates
        duplicates = {
            strategy: agents
            for strategy, agents in strategy_counts.items()
            if len(agents) > 1
        }

        assert not duplicates, f"Strategies in multiple agents: {duplicates}"
        print("✓ No duplicate strategies across agents")


# Run with: pytest tests/agents/test_agent_attribution_integration.py -v -s
