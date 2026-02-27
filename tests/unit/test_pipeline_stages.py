"""
Golden master and unit tests for the TradePlanner staged pipeline refactor.

This test file serves two purposes:
1. Golden master test: Verifies that the refactored pipeline produces identical
   outputs to the original _plan_trades_new_framework() method.
2. Unit tests: Tests each pipeline stage in isolation with mocked dependencies.

The golden master test should be run after every extraction step to ensure
behavioral equivalence.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from typing import Any, Optional
from unittest.mock import MagicMock, patch, AsyncMock

import pytest

from polytrader.signals.polymarket.pipeline_types import (
    PipelineAccumulators,
    PipelineState,
    EnrichedMarketContext,
    SelectedStrategies,
    GeneratedSignals,
    AggregatedSignals,
)


# ─── Fixtures ───


@pytest.fixture
def mock_market():
    """Create a mock Market with outcomes."""
    outcome = MagicMock()
    outcome.id = "outcome_1"
    outcome.price = Decimal("0.55")
    outcome.name = "Yes"

    market = MagicMock()
    market.id = "market_1"
    market.slug = "test-market"
    market.question = "Will this test pass?"
    market.outcomes = [outcome]
    market.liquidity = Decimal("50000")
    market.volume_24h = Decimal("10000")
    market.end_date = datetime.now(timezone.utc) + timedelta(days=7)
    market.condition_id = "0xabc123"
    market.category = "test"
    return market


@pytest.fixture
def mock_market_2():
    """Create a second mock Market."""
    outcome = MagicMock()
    outcome.id = "outcome_2"
    outcome.price = Decimal("0.40")
    outcome.name = "Yes"

    market = MagicMock()
    market.id = "market_2"
    market.slug = "test-market-2"
    market.question = "Another test?"
    market.outcomes = [outcome]
    market.liquidity = Decimal("30000")
    market.volume_24h = Decimal("5000")
    market.end_date = datetime.now(timezone.utc) + timedelta(days=14)
    market.condition_id = "0xdef456"
    market.category = "test"
    return market


@pytest.fixture
def mock_strategy_context():
    """Create a mock StrategyContext."""
    from polytrader.signals.polymarket.strategies.strategy_context import (
        StrategyContext,
        RiskLimits,
    )
    return StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        market_conditions=None,
        available_capital=Decimal("10000"),
    )


@pytest.fixture
def mock_accumulators():
    """Create fresh PipelineAccumulators."""
    return PipelineAccumulators()


# ─── Pipeline Types Tests ───


class TestPipelineTypes:
    """Test that pipeline boundary dataclasses work correctly."""

    def test_pipeline_accumulators_defaults(self):
        acc = PipelineAccumulators()
        assert acc.timings["total"] == 0.0
        assert acc.skip_counters["no_strategies_selected"] == 0
        assert acc.skip_counters["signals_processed"] == 0
        # New granular counters
        assert acc.skip_counters["timing_deferred"] == 0
        assert acc.skip_counters["timing_skipped"] == 0
        assert acc.skip_counters["slippage_rejected"] == 0
        assert acc.skip_counters["order_creation_failed"] == 0
        assert acc.execution_rejection_reasons == {}
        assert acc.stage_funnel["markets_offered"] == 0
        assert acc.stage_funnel["markets_with_orders"] == 0

    def test_pipeline_accumulators_mutation(self):
        """Accumulators must be mutable (passed by reference)."""
        acc = PipelineAccumulators()
        acc.skip_counters["no_strategies_selected"] += 1
        acc.timings["total"] = 5.0
        acc.execution_rejection_reasons["insufficient_net_edge"] = 3
        acc.stage_funnel["markets_offered"] += 5
        assert acc.skip_counters["no_strategies_selected"] == 1
        assert acc.timings["total"] == 5.0
        assert acc.execution_rejection_reasons["insufficient_net_edge"] == 3
        assert acc.stage_funnel["markets_offered"] == 5

    def test_pipeline_state_creation(self, mock_strategy_context):
        state = PipelineState(
            current_positions={},
            regime_position_scale=1.0,
            context=mock_strategy_context,
            market_data_cache={},
            factor_cache={},
            markets_to_process=[],
            account_equity=Decimal("10000"),
            max_trades=5,
            min_signal_strength=0.3,
            markets=[],
            accumulators=PipelineAccumulators(),
        )
        assert state.regime_position_scale == 1.0
        assert state.account_equity == Decimal("10000")
        assert state.max_trades == 5
        assert state.min_signal_strength == 0.3

    def test_enriched_market_context(self, mock_market, mock_strategy_context):
        enriched = EnrichedMarketContext(
            market=mock_market,
            conditions=MagicMock(),
            context=mock_strategy_context,
        )
        assert enriched.market.id == "market_1"

    def test_selected_strategies(self, mock_market, mock_strategy_context):
        selected = SelectedStrategies(
            market=mock_market,
            context=mock_strategy_context,
            strategies=[MagicMock()],
            strategy_selections=[MagicMock()],
        )
        assert len(selected.strategies) == 1

    def test_generated_signals(self, mock_market, mock_strategy_context):
        generated = GeneratedSignals(
            market=mock_market,
            context=mock_strategy_context,
            results=[MagicMock()],
            total_signals=3,
        )
        assert generated.total_signals == 3

    def test_aggregated_signals(self, mock_market, mock_strategy_context):
        aggregated = AggregatedSignals(
            market=mock_market,
            context=mock_strategy_context,
            aggregated_signals=[MagicMock()],
            results=[MagicMock()],
        )
        assert len(aggregated.aggregated_signals) == 1
        assert len(aggregated.results) == 1

    def test_results_forwarding(self, mock_market, mock_strategy_context):
        """Results MUST travel from GeneratedSignals → AggregatedSignals."""
        mock_results = [MagicMock(), MagicMock()]
        generated = GeneratedSignals(
            market=mock_market,
            context=mock_strategy_context,
            results=mock_results,
            total_signals=5,
        )
        aggregated = AggregatedSignals(
            market=mock_market,
            context=mock_strategy_context,
            aggregated_signals=[],
            results=generated.results,
        )
        # Same list reference
        assert aggregated.results is mock_results
        assert len(aggregated.results) == 2
